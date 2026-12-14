"""Waiting and processed tabs, and the log of outcomes and decisions."""

from __future__ import annotations

from pathlib import Path

import harness
import openpyxl
import pytest
from harness import (
    CHARGEBACK_REF,
    COMPLAINT_COLUMNS,
    PAYMENT_COLUMNS,
    TASK_PAYMENTS,
    WAITING_TASK_IDS,
    Service,
    complaint_links,
    complaint_row,
    entries,
    payment_row,
    row_segments,
    run_expecting_exit,
    text_of,
    write_xlsx,
)

EXPECTED_REASON = {
    "FC-00029": "currency differs",
    "FC-00033": "transaction ID and ARN point to different payments",
    "FC-00021": "payment was declined",
    "FC-00032": "payment not found",
    "FC-00025": "payment partly refunded",
    "FC-00027": "several complaints for one payment",
    "FC-00038": "several complaints for one payment",
    "FC-00040": "several complaints for one payment",
    "FC-00036": "reason needs review",
    "FC-00001": "several complaints for one payment",
    "FC-00022": "payment is pending",
    "FC-00031": "several candidate payments",
    "FC-00024": "payment already charged back",
    "FC-00023": "payment was refunded",
    "FC-00026": "payment already charged back",
    "FC-00028": "amount differs",
}


@pytest.mark.scenario("processing-overview/waiting-tab/waiting-complaints-after-start")
def test_waiting_tab_lists_the_16_complaints_oldest_first_with_their_reasons(
    task_service: Service,
) -> None:
    # Given the task's files processed with refusal share 0 %
    html = task_service.get("/").text
    # Then the tab lists exactly the 16 complaints, oldest received first
    assert complaint_links(html) == WAITING_TASK_IDS
    # And each row has its merchant, disputed amount, currency, received time and reasons
    rows = row_segments(html, WAITING_TASK_IDS)
    for cid, reason in EXPECTED_REASON.items():
        assert reason in rows[cid], (cid, rows[cid])
    assert all(
        v in rows["FC-00029"] for v in ("Metro Basket", "152.25", "EUR", "2026-10-09 22:58:00")
    )


@pytest.mark.scenario("processing-overview/waiting-tab/decided-complaint-leaves-the-waiting-tab")
def test_a_cancelled_complaint_leaves_the_waiting_tab_and_appears_on_processed(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # When the operator cancels FC-00032
    assert svc.cancel("FC-00032", "checked with issuer").status_code == 303
    # Then it is not waiting and is on the processed tab
    assert "FC-00032" not in svc.waiting_ids()
    assert len(svc.waiting_ids()) == 15
    assert "FC-00032" in complaint_links(svc.processed_html())


@pytest.mark.scenario("processing-overview/waiting-tab/nothing-waiting")
def test_waiting_tab_says_nothing_is_waiting_when_every_complaint_is_decided(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # When every waiting complaint has been decided
    for cid in WAITING_TASK_IDS:
        assert svc.cancel(cid, "closing the queue").status_code == 303, cid
    # Then the waiting tab says that no complaints are waiting
    page = svc.get("/")
    assert page.status_code == 200
    assert "no complaints are waiting" in text_of(page.text).lower()
    assert complaint_links(page.text) == []


@pytest.mark.scenario("processing-overview/processed-tab/processed-complaints-after-start")
def test_processed_tab_lists_82_automatic_one_withdrawn_and_one_skipped_duplicate(
    task_service: Service,
) -> None:
    # Given the task's files processed with refusal share 0 %
    text = text_of(task_service.processed_html())
    # Then the processed tab has 82 automatic chargebacks, FC-00037 withdrawn, FC-00002 skipped
    html = task_service.processed_html()
    assert text.count("chargeback initiated automatically") == 82
    assert text.count("closed: withdrawn") == 1 and text.count("duplicate row skipped") == 1
    # And each outcome is in its own complaint's entry
    (withdrawn,) = entries(html, "FC-00037")
    assert "closed: withdrawn" in withdrawn
    skipped = [e for e in entries(html, "FC-00002") if "duplicate row skipped" in e]
    assert len(skipped) == 1 and len(entries(html, "FC-00002")) == 2
    # And chargeback rows carry the payment, the amount, currency and a network reference
    (auto,) = entries(html, "FC-00100")
    assert "chargeback initiated automatically" in auto
    assert "TXN-000053" in auto and "420.68" in auto and "USD" in auto
    assert CHARGEBACK_REF.search(auto)
    assert len(CHARGEBACK_REF.findall(text)) >= 82


@pytest.mark.scenario("processing-overview/processed-tab/manual-decision-appears-first")
def test_a_manual_chargeback_is_the_first_entry_of_the_processed_tab(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # When the operator initiates the chargeback of FC-00025
    assert svc.initiate("FC-00025", "TXN-000025", "188.41").status_code == 303
    # Then FC-00025 is the first entry with outcome, amount, currency and reference
    html = svc.processed_html()
    assert complaint_links(html)[0] == "FC-00025"
    first = row_segments(html, complaint_links(html)[:2])["FC-00025"]
    assert "chargeback initiated manually" in first
    assert "188.41" in first and "GBP" in first and CHARGEBACK_REF.search(first)


@pytest.mark.scenario("processing-overview/log-outcomes-and-decisions/start-up-summary")
def test_start_up_log_has_the_loaded_counts_and_the_outcome_summary(task_service: Service) -> None:
    # Given the task's files and refusal share 0 %
    # Then the log has one line with 500 payments and 100 complaint rows
    loaded = task_service.events("files_loaded")
    assert len(loaded) == 1
    assert (loaded[0]["payments"], loaded[0]["complaint_rows"]) == ("500", "100")
    # And one line with 82 automatic chargebacks, 16 waiting, 1 withdrawn and 1 duplicate row
    done = task_service.events("startup_done")
    assert len(done) == 1
    assert (done[0]["auto"], done[0]["waiting"]) == ("82", "16")
    assert (done[0]["withdrawn"], done[0]["duplicates"]) == ("1", "1")
    # And a line per complaint outcome, e.g. FC-00100
    line = next(
        e for e in task_service.events("complaint_processed") if e["complaint_id"] == "FC-00100"
    )
    assert line["transaction_id"] == "TXN-000053" and line["amount"] == "420.68"
    assert line["currency"] == "USD"


@pytest.mark.scenario("processing-overview/log-outcomes-and-decisions/decision-logged")
def test_operator_decisions_are_logged_with_the_complaint_and_the_outcome(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # When the operator cancels FC-00032 with a comment and initiates FC-00025
    svc.cancel("FC-00032", "Not our payment, issuer informed")
    svc.initiate("FC-00025", "TXN-000025", "188.41")
    # Then the log has a decision line for each
    cancelled = harness.await_event(svc, "decision", lambda e: e["complaint_id"] == "FC-00032")
    assert cancelled["outcome"] == "cancelled"
    manual = harness.await_event(svc, "decision", lambda e: e["complaint_id"] == "FC-00025")
    assert manual["outcome"] == "chargeback initiated manually"
    assert (manual["transaction_id"], manual["amount"], manual["currency"]) == (
        "TXN-000025", "188.41", "GBP",
    )  # fmt: skip


@pytest.mark.scenario("processing-overview/log-outcomes-and-decisions/refused-start-logged")
def test_a_refused_start_logs_the_file_and_the_missing_column(tmp_path: Path) -> None:
    # Given a complaints file without the `reason` column
    columns = [c for c in COMPLAINT_COLUMNS if c != "reason"]
    p = write_xlsx(tmp_path / "payments.xlsx", PAYMENT_COLUMNS, [payment_row(1)])
    c = write_xlsx(tmp_path / "complaints.xlsx", columns, [complaint_row(1)])
    # When the service refuses to start
    code, logs = run_expecting_exit(p, c)
    # Then the log has an ERROR line naming the file and the column, and the refusal
    assert code != 0
    events = harness.parse_log(logs)
    problem = [e for e in events if e["event"] == "input_problem"]
    assert any(
        "complaints.xlsx" in e["file"] and e["column"] == "reason" and e["level"] == "ERROR"
        for e in problem
    ), logs
    assert any(e["event"] == "startup_refused" for e in events)


@pytest.mark.scenario("processing-overview/no-personal-data-in-logs/no-personal-data-in-logs")
def test_logs_contain_no_cardholder_data_and_no_comment_text(fresh_task_service: Service) -> None:
    svc = fresh_task_service
    comment = "SECRET-COMMENT-7f3a9c"
    # Given the task's files started, and the operator initiating and cancelling with comments
    assert svc.initiate("FC-00025", "TXN-000025", "188.41").status_code == 303
    assert svc.cancel("FC-00032", comment).status_code == 303
    assert svc.cancel("FC-00031", comment + "-2").status_code == 303
    harness.await_event(svc, "decision", lambda e: e["complaint_id"] == "FC-00031")
    # When the whole log is read
    logs = svc.logs()
    # Then no cardholder name, email or phone of the payments file, and no comment text, is in it
    ws = openpyxl.load_workbook(TASK_PAYMENTS, read_only=True).active
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    idx = {h: header.index(h) for h in ("cardholder_name", "cardholder_email", "cardholder_phone")}
    values = {
        str(row[i]).strip()
        for row in ws.iter_rows(min_row=2, values_only=True)
        for i in idx.values()
        if row[i]
    }
    assert len(values) > 300
    leaked = sorted(v for v in values if v in logs)
    assert leaked == []
    assert "SECRET-COMMENT" not in logs
