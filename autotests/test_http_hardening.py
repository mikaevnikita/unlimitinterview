"""Request ids, input refusal, cross-site refusal, required settings and contract conformance."""

from __future__ import annotations

from pathlib import Path

import harness
import pytest
from harness import (
    TASK_COMPLAINTS,
    TASK_PAYMENTS,
    Service,
    offers_chargeback,
    run_expecting_exit,
    text_of,
)
from openapi_spec_validator.readers import read_from_filename

CONTRACT = Path(__file__).resolve().parent.parent / "api" / "openapi.yaml"


# ---------------------------------------------------------------- observability


def test_request_id_is_returned_and_written_in_the_request_log_line(task_service: Service) -> None:
    # When a request carries X-Request-ID: req-123
    r = task_service.get("/", headers={"X-Request-ID": "req-123"})
    # Then the response returns it and the `request` log line carries it
    assert r.headers["x-request-id"] == "req-123"
    line = harness.await_event(task_service, "request", lambda e: e.get("request_id") == "req-123")
    assert line["method"] == "GET" and line["path"] == "/" and line["status"] == "200"
    # And without the header an id is generated, returned and logged
    r2 = task_service.get("/processed")
    generated = r2.headers["x-request-id"]
    assert 1 <= len(generated) <= 64 and generated != "req-123"
    harness.await_event(task_service, "request", lambda e: e.get("request_id") == generated)
    # And an unsafe id (65 characters) is replaced by a generated one
    r3 = task_service.get("/", headers={"X-Request-ID": "a" * 65})
    assert r3.headers["x-request-id"] != "a" * 65


# ---------------------------------------------------------------- security baseline


def test_malformed_oversized_and_unexpected_input_is_refused_and_changes_nothing(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    waiting = svc.waiting_ids()
    page_before = text_of(svc.page("FC-00025").text)
    big = "9" * 20_000  # the form body is far above 16 KiB
    attempts = [
        # (path, form data, expected status)
        ("/complaints/FC-00025/chargeback", {"transaction_id": "TXN-000025", "amount": big}, 413),
        ("/complaints/FC-00032/cancel", {"comment": big}, 413),
        ("/complaints/FC-00025/chargeback", {"transaction_id": "TXN-000025", "amount": "abc"}, 422),
        ("/complaints/FC-00025/chargeback", {"transaction_id": "TXN-000025"}, 422),
        ("/complaints/FC-00025/chargeback", {"transaction_id": "T" * 1000, "amount": "1.00"}, 422),
        ("/complaints/FC-00025/chargeback", {"transaction_id": "TXN-1", "amount": "1" * 33}, 422),
        ("/complaints/FC-00032/cancel", {}, 422),
        ("/complaints/FC-99999/chargeback", {"transaction_id": "x", "amount": "1.00"}, 404),
        ("/complaints/FC-99999/cancel", {"comment": "x"}, 404),
    ]  # fmt: skip
    for path, data, status in attempts:
        r = svc.post(path, data=data)
        assert r.status_code == status, (path, list(data), r.status_code)
        assert "Traceback" not in r.text
    # Then the waiting list, the complaint, its remaining amount and the chargebacks are unchanged
    assert svc.waiting_ids() == waiting
    assert text_of(svc.page("FC-00025").text) == page_before
    assert "chargeback initiated manually" not in text_of(svc.processed_html())
    assert "cancelled" not in text_of(svc.processed_html())


def test_cross_site_posts_to_both_routes_are_forbidden_and_change_nothing(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    waiting = svc.waiting_ids()
    for headers in (
        {"Sec-Fetch-Site": "cross-site"},
        {"Origin": "http://evil.example"},
    ):
        # When a cross-site form post reaches each decision route
        a = svc.post(
            "/complaints/FC-00025/chargeback",
            data={"transaction_id": "TXN-000025", "amount": "188.41"},
            headers=headers,
        )
        b = svc.post("/complaints/FC-00032/cancel", data={"comment": "forged"}, headers=headers)
        # Then both are refused with 403
        assert (a.status_code, b.status_code) == (403, 403), headers
    # And nothing changed
    assert svc.waiting_ids() == waiting
    assert "chargeback initiated manually" not in text_of(svc.processed_html())
    # And a same-origin post is not blanket-refused (an invalid comment is refused as input)
    ok_headers = {"Sec-Fetch-Site": "same-origin", "Origin": svc.base_url}
    same = svc.post("/complaints/FC-00032/cancel", data={"comment": ""}, headers=ok_headers)
    assert same.status_code == 422


@pytest.mark.parametrize("variable", ["PAYMENTS_FILE", "COMPLAINTS_FILE"])
def test_missing_required_file_setting_stops_the_start_naming_the_variable(variable: str) -> None:
    # Given the required variable is not set
    code, logs = run_expecting_exit(TASK_PAYMENTS, TASK_COMPLAINTS, env={variable: None})
    # Then the start is refused with a message naming it
    assert code != 0
    assert variable in logs


# ---------------------------------------------------------------- HTTP API


def _contract() -> dict:
    spec, _ = read_from_filename(str(CONTRACT))
    return dict(spec)


def _resolve(spec: dict, node: dict) -> dict:
    while "$ref" in node:
        target = spec
        for part in node["$ref"].lstrip("#/").split("/"):
            target = target[part]
        node = target
    return node


def _documented(spec: dict, path: str, method: str) -> dict[str, dict]:
    op = spec["paths"][path][method]
    return {code: _resolve(spec, r) for code, r in op["responses"].items()}


def test_every_contract_operation_exists_and_every_answer_matches_the_contract(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    spec = _contract()
    cb = "/complaints/{complaint_id}/chargeback"
    cancel = "/complaints/{complaint_id}/cancel"
    cross = {"Sec-Fetch-Site": "cross-site"}
    big = "9" * 20_000
    # Every (path template, method, answer, documented status) the app can give, produced by
    # real requests.
    probes = [
        ("/", "get", lambda: svc.get("/"), "200"),
        ("/processed", "get", lambda: svc.get("/processed"), "200"),
        ("/complaints/{complaint_id}", "get", lambda: svc.page("FC-00025"), "200"),
        ("/complaints/{complaint_id}", "get", lambda: svc.page("FC-99999"), "404"),
        (cb, "post", lambda: svc.initiate("FC-00025", "TXN-000025", "abc"), "422"),
        (cb, "post", lambda: svc.initiate("FC-99999", "TXN-000025", "1.00"), "404"),
        (cb, "post", lambda: svc.initiate("FC-00025", "TXN-000025", "1.00", headers=cross), "403"),
        (cb, "post", lambda: svc.initiate("FC-00025", "TXN-000025", big), "413"),
        (cb, "post", lambda: svc.initiate("FC-00021", "TXN-000021", "1.00"), "409"),
        (cb, "post", lambda: svc.initiate("FC-00025", "TXN-000025", "188.41"), "303"),
        (cancel, "post", lambda: svc.cancel("FC-00032", ""), "422"),
        (cancel, "post", lambda: svc.cancel("FC-99999", "x"), "404"),
        (cancel, "post", lambda: svc.cancel("FC-00032", "x", headers=cross), "403"),
        (cancel, "post", lambda: svc.cancel("FC-00032", big), "413"),
        (cancel, "post", lambda: svc.cancel("FC-00032", "checked"), "303"),
        (cancel, "post", lambda: svc.cancel("FC-00032", "again"), "409"),
    ]  # fmt: skip
    seen: set[tuple[str, str]] = set()
    for path, method, call, expected in probes:
        r = call()
        documented = _documented(spec, path, method)
        # Then the status is the expected one and is documented for that operation
        assert str(r.status_code) == expected, (path, method, r.status_code, r.text[:200])
        assert expected in documented
        seen.add((path, method))
        # And the media type is the documented one
        content = documented[expected].get("content")
        if content:
            assert r.headers["content-type"].split(";")[0] in content, (path, expected)
        if expected == "303":
            assert r.headers["location"].startswith("/complaints/FC-")
            assert "location" in {h.lower() for h in documented["303"]["headers"]}
        if expected in ("200", "303"):
            assert r.headers.get("x-request-id")
    # Then every operation of the contract was exercised, so each exists in the app
    contract_ops = {(p, m) for p, item in spec["paths"].items() for m in item}
    assert contract_ops == seen
    # And the app answers no route the contract does not list (no docs, no health: ADR 0006)
    for extra in ("/docs", "/redoc", "/openapi.json", "/health", "/ready"):
        assert svc.get(extra).status_code == 404, extra


def test_malformed_forms_are_refused_and_unknown_fields_are_ignored(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    waiting = svc.waiting_ids()
    cancel, chargeback = "/complaints/FC-00032/cancel", "/complaints/FC-00025/chargeback"
    refused = [
        svc.post(cancel, data={}),                                          # missing field
        svc.post(cancel, data={"comment": ""}),                             # empty field
        svc.post(cancel, data={"comment": "c" * 2001}),                     # too long
        svc.post(cancel, content=b'{"comment": "x"}',
                 headers={"Content-Type": "application/json"}),              # not a form
        svc.post(cancel, content=b"comment", headers={"Content-Type": "text/plain"}),
        svc.post(chargeback, data={"transaction_id": "TXN-000025"}),        # missing amount
        svc.post(chargeback, data={"transaction_id": "TXN-000025", "amount": ""}),  # empty
        svc.post(chargeback, data={"amount": "1.00"}),                      # missing candidate
    ]  # fmt: skip
    # Then every one is refused as input (422) and nothing changed
    assert [r.status_code for r in refused] == [422] * len(refused)
    assert all("Traceback" not in r.text for r in refused)
    assert svc.waiting_ids() == waiting
    assert not offers_chargeback(svc.page("FC-00032").text)
    # And an extra unknown field is ignored: the valid decision is applied
    ok = svc.post(cancel, data={"comment": "valid", "unexpected": "ignored"})
    assert ok.status_code == 303
    assert "FC-00032" not in svc.waiting_ids()
