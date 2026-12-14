"""Operator screens and decisions on the task's waiting complaints (black-box, through HTTP)."""

from __future__ import annotations

import time

import pytest
from harness import (
    CHARGEBACK_REF,
    Service,
    Starter,
    complaint_links,
    input_value,
    offers_cancel,
    offers_chargeback,
    remaining_after,
    row_segments,
    run_parallel,
    text_of,
)

# ---------------------------------------------------------------- showing a complaint


@pytest.mark.scenario("manual-review/show-a-waiting-complaint/complaint-with-one-candidate")
def test_waiting_complaint_shows_its_fields_reason_and_the_candidate_payment(
    task_service: Service,
) -> None:
    # Given waiting complaint FC-00025
    # When the operator opens it
    page = task_service.page("FC-00025")
    text = text_of(page.text)
    # Then the complaint's fields are shown
    assert page.status_code == 200
    for value in ("FC-00025", "TXN-000025", "ARN-800000025", "2026-10-16 21:33:00", "2026-10-04",
                  "Cloud Atlas Media", "CARD-0125", "376.82", "UNRECOGNIZED_TRANSACTION",
                  "Cardholder reports unauthorized payment."):  # fmt: skip
        assert value in text, value
    # And the reason and the payment with its cardholder, amounts and remaining amount
    assert "payment partly refunded" in text
    for value in ("William Davies", "william.davies91@example.org", "+447700900412", "ORD-10025",
                  "ARN-800000025", "VISA", "SETTLED", "2026-10-04 21:33:00", "376.82", "GBP",
                  "188.41"):  # fmt: skip
        assert value in text, value
    assert offers_chargeback(page.text) and offers_cancel(page.text)


@pytest.mark.scenario("manual-review/show-a-waiting-complaint/complaint-with-several-candidates")
def test_waiting_complaint_with_three_candidates_shows_each_with_its_remaining_amount(
    task_service: Service,
) -> None:
    # Given waiting complaint FC-00031 (three payments of 51.43 GBP, nothing refunded)
    text = text_of(task_service.page("FC-00031").text)
    # Then all three are shown with their fields and remaining amount
    for txn in ("TXN-000031", "TXN-000032", "TXN-000033"):
        assert txn in text
    assert text.count("51.43") >= 3
    assert "several candidate payments" in text
    assert text.count("William Davies") >= 3


@pytest.mark.scenario("manual-review/show-a-waiting-complaint/complaint-without-candidates")
def test_waiting_complaint_without_candidates_offers_only_cancel(task_service: Service) -> None:
    # Given waiting complaint FC-00032 (TXN-999999 does not exist)
    page = task_service.page("FC-00032")
    text = text_of(page.text)
    # Then both reasons are shown, there is no candidate, and only cancel is offered
    assert "transaction ID not found" in text and "payment not found" in text
    assert "TXN-" not in text.replace("TXN-999999", "")
    assert offers_cancel(page.text)
    assert not offers_chargeback(page.text)


@pytest.mark.scenario("manual-review/show-a-waiting-complaint/complaint-that-is-not-waiting")
def test_complaint_charged_back_automatically_shows_outcome_and_offers_no_action(
    task_service: Service,
) -> None:
    # Given FC-00100, charged back automatically
    page = task_service.page("FC-00100")
    text = text_of(page.text)
    # Then the outcome and chargeback reference are shown and no action is offered
    assert "chargeback initiated automatically" in text
    assert CHARGEBACK_REF.search(text)
    assert not offers_chargeback(page.text) and not offers_cancel(page.text)


@pytest.mark.scenario("manual-review/show-a-waiting-complaint/unknown-complaint")
def test_unknown_complaint_id_gives_a_page_saying_it_was_not_found(task_service: Service) -> None:
    # When the operator opens FC-99999, which was not loaded
    page = task_service.page("FC-99999")
    # Then the answer is 404 with a page saying so
    assert page.status_code == 404
    assert page.headers["content-type"].startswith("text/html")
    assert "complaint was not found" in text_of(page.text).lower()


# ---------------------------------------------------------------- remaining amount


@pytest.mark.scenario("manual-review/remaining-amount/remaining-after-a-chargeback-of-this-service")
def test_remaining_amount_drops_by_a_chargeback_initiated_by_the_service(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # Given TXN-000027 of 402.53 EUR, the candidate of waiting FC-00027 and FC-00040
    assert remaining_after(text_of(svc.page("FC-00040").text), "TXN-000027") == "402.53 EUR"
    # When a chargeback of 100.00 is initiated for FC-00027
    r = svc.initiate("FC-00027", "TXN-000027", "100.00")
    assert r.status_code == 303
    # Then the other complaint on that payment shows the remaining amount 302.53
    assert remaining_after(text_of(svc.page("FC-00040").text), "TXN-000027") == "302.53 EUR"


# ---------------------------------------------------------------- default amount


@pytest.mark.scenario(
    "manual-review/initiate-chargeback-manually/default-amount-is-the-disputed-amount"
)
def test_proposed_amount_is_the_payment_amount_when_the_dispute_is_larger(
    task_service: Service,
) -> None:
    # Given FC-00028 (disputed 465.19, TXN-000028 of 445.19 USD, nothing refunded)
    page = task_service.page("FC-00028")
    # Then the proposed amount is 445.19 in USD
    assert input_value(page.text, "amount") == "445.19"
    assert "USD" in text_of(page.text)


@pytest.mark.scenario(
    "manual-review/initiate-chargeback-manually/default-amount-is-capped-by-the-remaining-amount"
)
def test_proposed_amount_is_capped_by_the_remaining_amount(task_service: Service) -> None:
    # Given FC-00025 (disputed 376.82, remaining 188.41 GBP)
    page = task_service.page("FC-00025")
    # Then the proposed amount is 188.41 in GBP
    assert input_value(page.text, "amount") == "188.41"
    assert "GBP" in text_of(page.text)


@pytest.mark.scenario(
    "manual-review/initiate-chargeback-manually/no-default-amount-when-currencies-differ"
)
def test_no_proposed_amount_when_complaint_and_payment_currencies_differ(
    task_service: Service,
) -> None:
    # Given FC-00029 (152.25 EUR disputed, TXN-000029 in GBP)
    page = task_service.page("FC-00029")
    # Then the amount field is empty and the page asks for an amount in GBP
    assert input_value(page.text, "amount") == ""
    assert "GBP" in text_of(page.text)


# ---------------------------------------------------------------- initiating


@pytest.mark.scenario(
    "manual-review/initiate-chargeback-manually/initiate-with-the-proposed-amount"
)
def test_initiating_with_the_proposed_amount_moves_the_complaint_to_processed(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # Given waiting FC-00025 with the proposed amount 188.41
    assert "FC-00025" in svc.waiting_ids()
    # When the operator initiates it on TXN-000025 and the network accepts
    r = svc.initiate("FC-00025", "TXN-000025", "188.41")
    # Then the answer redirects to the complaint page
    assert r.status_code == 303
    assert r.headers["location"] == "/complaints/FC-00025"
    # And it is processed: outcome, amount, currency and a network reference
    text = text_of(svc.page("FC-00025").text)
    assert "chargeback initiated manually" in text
    assert "188.41" in text and "GBP" in text and CHARGEBACK_REF.search(text)
    assert "FC-00025" not in svc.waiting_ids()
    # And the remaining amount of TXN-000025 is 0.00 (the labelled field, not any "0.00")
    assert remaining_after(text, "TXN-000025") == "0.00 GBP"


@pytest.mark.scenario("manual-review/initiate-chargeback-manually/initiate-a-smaller-amount")
def test_initiating_a_smaller_amount_records_exactly_that_amount(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # When the operator initiates 100.00 for FC-00027 on TXN-000027
    assert svc.initiate("FC-00027", "TXN-000027", "100.00").status_code == 303
    # Then a chargeback of 100.00 EUR on TXN-000027 is recorded
    text = text_of(svc.page("FC-00027").text)
    assert "chargeback initiated manually" in text
    assert "100.00" in text and "EUR" in text and "TXN-000027" in text


@pytest.mark.scenario("manual-review/initiate-chargeback-manually/choose-one-of-several-candidates")
def test_chargeback_is_recorded_on_the_chosen_candidate_in_its_currency(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # Given FC-00033, whose two identifiers point to TXN-000036 (USD) and TXN-000035 (GBP)
    page = text_of(svc.page("FC-00033").text)
    assert "TXN-000036" in page and "TXN-000035" in page
    # When the operator chooses TXN-000035 and initiates 227.36
    assert svc.initiate("FC-00033", "TXN-000035", "227.36").status_code == 303
    # Then the chargeback is recorded on TXN-000035 in GBP
    text = text_of(svc.page("FC-00033").text)
    assert "chargeback initiated manually" in text
    assert "TXN-000035" in text and "227.36" in text and "GBP" in text


@pytest.mark.scenario("manual-review/initiate-chargeback-manually/pending-payment-is-allowed")
def test_a_chargeback_on_a_pending_payment_is_accepted(fresh_task_service: Service) -> None:
    svc = fresh_task_service
    # Given FC-00022 on pending payment TXN-000022 (74.73 USD)
    page = svc.page("FC-00022")
    assert offers_chargeback(page.text)
    # When the operator initiates 74.73 and the network accepts
    assert svc.initiate("FC-00022", "TXN-000022", "74.73").status_code == 303
    # Then it is processed with the outcome "chargeback initiated manually"
    assert "chargeback initiated manually" in text_of(svc.page("FC-00022").text)


# ---------------------------------------------------------------- refusals


def _unchanged(svc: Service, before_waiting: list[str]) -> None:
    assert svc.waiting_ids() == before_waiting
    assert "chargeback initiated manually" not in text_of(svc.processed_html())


@pytest.mark.scenario(
    "manual-review/refuse-invalid-manual-chargeback/amount-above-the-remaining-amount"
)
def test_amount_above_the_remaining_amount_is_refused_and_nothing_changes(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    before = svc.waiting_ids()
    # When the operator enters 200.00 for FC-00025 (188.41 remaining)
    r = svc.initiate("FC-00025", "TXN-000025", "200.00")
    # Then it is refused with the message and nothing changes
    assert r.status_code == 422
    assert "amount is greater than the remaining 188.41" in text_of(r.text)
    _unchanged(svc, before)
    assert "188.41" in text_of(svc.page("FC-00025").text)


@pytest.mark.scenario("manual-review/refuse-invalid-manual-chargeback/zero-or-invalid-amount")
@pytest.mark.parametrize("amount", ["0", "-5", "10.001", "abc"])
def test_zero_negative_three_decimal_or_text_amount_is_refused(
    fresh_task_service: Service, amount: str
) -> None:
    svc = fresh_task_service
    before = svc.waiting_ids()
    # When the operator enters 0, -5, 10.001 or "abc"
    r = svc.initiate("FC-00025", "TXN-000025", amount)
    # Then it is refused with the message and nothing changes
    assert r.status_code == 422
    assert "amount must be a positive number with at most two decimals" in text_of(r.text)
    _unchanged(svc, before)


@pytest.mark.scenario("manual-review/refuse-invalid-manual-chargeback/no-candidate-chosen")
def test_initiating_without_choosing_one_of_three_candidates_is_refused(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    before = svc.waiting_ids()
    # When the operator initiates FC-00031 without choosing a payment
    r = svc.initiate("FC-00031", "", "51.43")
    # Then it is refused with "choose a payment" and nothing changes
    assert r.status_code == 422
    assert "choose a payment" in text_of(r.text)
    _unchanged(svc, before)


@pytest.mark.scenario(
    "manual-review/refuse-invalid-manual-chargeback/payment-outside-the-candidates"
)
def test_a_payment_that_is_not_a_candidate_is_refused_and_nothing_changes(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    before = svc.waiting_ids()
    # When a chargeback for FC-00031 is requested on TXN-000053, not one of its candidates
    r = svc.initiate("FC-00031", "TXN-000053", "51.43")
    # Then it is refused and nothing changes (TXN-000053 keeps its automatic chargeback only)
    assert r.status_code == 422
    _unchanged(svc, before)
    assert "chargeback initiated manually" not in text_of(svc.page("FC-00031").text)


@pytest.mark.scenario("manual-review/refuse-invalid-manual-chargeback/declined-payment-is-refused")
def test_declined_payment_has_no_initiate_action_and_a_direct_request_is_refused(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    before = svc.waiting_ids()
    # Given FC-00021 on declined TXN-000021
    page = svc.page("FC-00021")
    # Then the initiate action is not offered
    assert not offers_chargeback(page.text)
    # And a direct request is refused with "payment was declined" and nothing changes
    r = svc.initiate("FC-00021", "TXN-000021", "10.00")
    assert r.status_code == 409
    assert "payment was declined" in text_of(r.text)
    _unchanged(svc, before)


@pytest.mark.scenario(
    "manual-review/refuse-invalid-manual-chargeback/fully-refunded-payment-is-refused"
)
def test_refunded_payment_has_no_initiate_action_and_a_direct_request_is_refused(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    before = svc.waiting_ids()
    # Given FC-00023 on refunded TXN-000023
    assert not offers_chargeback(svc.page("FC-00023").text)
    # When a direct request arrives
    r = svc.initiate("FC-00023", "TXN-000023", "10.00")
    # Then it is refused with "payment was refunded" and nothing changes
    assert r.status_code == 409
    assert "payment was refunded" in text_of(r.text)
    _unchanged(svc, before)


@pytest.mark.scenario("manual-review/refuse-invalid-manual-chargeback/nothing-remaining")
def test_payment_charged_back_in_full_has_no_initiate_action_and_a_request_is_refused(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    before = svc.waiting_ids()
    # Given FC-00024 on TXN-000024, already charged back in full (remaining 0.00)
    page = svc.page("FC-00024")
    assert not offers_chargeback(page.text)
    # When a direct request arrives
    r = svc.initiate("FC-00024", "TXN-000024", "1.00")
    # Then it is refused with "nothing remains to charge back" and nothing changes
    assert r.status_code == 409
    assert "nothing remains to charge back" in text_of(r.text)
    _unchanged(svc, before)


@pytest.mark.scenario(
    "manual-review/network-refuses-manual-chargeback/network-refuses-a-manual-chargeback"
)
def test_network_refusing_a_manual_chargeback_keeps_the_complaint_waiting_and_allows_a_retry(
    start: Starter,
) -> None:
    # Given the task data and a network that refuses every chargeback
    svc = start(refusal="100")
    # When the operator initiates FC-00028 (445.19 on TXN-000028)
    r = svc.initiate("FC-00028", "TXN-000028", "445.19")
    # Then it is refused with "network refused the chargeback", the complaint stays waiting
    assert r.status_code == 409
    assert "network refused the chargeback" in text_of(r.text)
    assert "FC-00028" in svc.waiting_ids()
    text = text_of(svc.page("FC-00028").text)
    assert not CHARGEBACK_REF.search(text) and "445.19" in text
    row = row_segments(svc.get("/").text, svc.waiting_ids())["FC-00028"]
    assert "network refused the chargeback" in row
    # And the operator can initiate again (the action is still offered and is answered, not locked)
    assert offers_chargeback(svc.page("FC-00028").text)
    again = svc.initiate("FC-00028", "TXN-000028", "445.19")
    assert again.status_code == 409 and "network refused the chargeback" in text_of(again.text)
    # And the refusal is logged
    refusals = [e for e in svc.events("network_refused") if e["complaint_id"] == "FC-00028"]
    assert len(refusals) >= 2  # start-up processing and the operator's attempts each log one


# ---------------------------------------------------------------- cancelling


@pytest.mark.scenario("manual-review/cancel-complaint/cancel-with-a-comment")
def test_cancelling_with_a_comment_moves_the_complaint_to_processed(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    comment = "Not our payment, issuer informed"
    # When the operator cancels FC-00032 with a comment
    r = svc.cancel("FC-00032", comment)
    # Then it redirects, and the complaint is processed as "cancelled" with that comment
    assert r.status_code == 303 and r.headers["location"] == "/complaints/FC-00032"
    text = text_of(svc.page("FC-00032").text)
    assert "cancelled" in text and comment in text and not CHARGEBACK_REF.search(text)
    assert comment in text_of(svc.processed_html())


@pytest.mark.scenario("manual-review/cancel-complaint/cancel-without-a-comment")
@pytest.mark.parametrize("comment", ["", "   "])
def test_cancelling_with_an_empty_or_blank_comment_is_refused(
    fresh_task_service: Service, comment: str
) -> None:
    svc = fresh_task_service
    # When the operator cancels FC-00032 with an empty comment or only spaces
    r = svc.cancel("FC-00032", comment)
    # Then it is refused with "a comment is required" and FC-00032 stays waiting
    assert r.status_code == 422
    assert "a comment is required" in text_of(r.text)
    assert "FC-00032" in svc.waiting_ids()


@pytest.mark.scenario("manual-review/cancel-complaint/comment-too-long")
def test_a_501_character_comment_is_refused_and_a_500_character_one_is_accepted(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # When the operator cancels with a comment of 501 characters
    r = svc.cancel("FC-00032", "x" * 501)
    # Then it is refused and the complaint stays waiting
    assert r.status_code == 422
    assert "the comment may be at most 500 characters" in text_of(r.text)
    assert "FC-00032" in svc.waiting_ids()
    # And 500 characters are accepted
    assert svc.cancel("FC-00032", "y" * 500).status_code == 303
    assert "FC-00032" not in svc.waiting_ids()


@pytest.mark.scenario("manual-review/cancel-complaint/comment-is-shown-as-text")
def test_script_in_a_comment_is_shown_as_plain_text_and_not_run(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    payload = "<script>alert(1)</script>"
    # When the operator cancels with a comment holding a script tag
    assert svc.cancel("FC-00032", payload).status_code == 303
    # Then the processed tab shows it escaped, as text, and the raw tag is not in the HTML
    html = svc.processed_html()
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert payload not in html
    assert payload in text_of(html)


# ---------------------------------------------------------------- first decision wins


@pytest.mark.scenario("manual-review/first-decision-wins/two-operators-decide-at-once")
def test_of_two_operators_deciding_at_once_exactly_one_decision_is_applied(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # Given FC-00028 waiting
    # When one operator initiates and the other cancels at the same moment
    initiate, cancel = run_parallel(
        [
            lambda: svc.initiate("FC-00028", "TXN-000028", "445.19"),
            lambda: svc.cancel("FC-00028", "operator two"),
        ]
    )
    # Then exactly one is applied and the other says "already decided" with the applied outcome
    assert sorted([initiate.status_code, cancel.status_code]) == [303, 409]
    if initiate.status_code == 303:
        winner, loser, outcome = initiate, cancel, "chargeback initiated manually"
    else:
        winner, loser, outcome = cancel, initiate, "cancelled"
    assert f"already decided: {outcome}" in text_of(loser.text)
    final = text_of(svc.page("FC-00028").text)
    assert outcome in final
    assert text_of(svc.processed_html()).count("FC-00028") == 1
    assert winner.status_code == 303


@pytest.mark.scenario("manual-review/first-decision-wins/double-click")
def test_submitting_the_initiate_of_fc_00022_twice_records_one_chargeback(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # When the operator submits the initiate of FC-00022 twice at once
    results = run_parallel([lambda: svc.initiate("FC-00022", "TXN-000022", "74.73")] * 2)
    # Then exactly one chargeback is recorded and the other submit is refused
    assert sorted(r.status_code for r in results) == [303, 409]
    loser = next(r for r in results if r.status_code == 409)
    assert "already decided" in text_of(loser.text)
    assert len(CHARGEBACK_REF.findall(text_of(svc.page("FC-00022").text))) == 1
    assert text_of(svc.processed_html()).count("chargeback initiated manually") == 1


@pytest.mark.scenario("manual-review/first-decision-wins/two-complaints-on-one-payment-at-once")
def test_two_complaints_charging_the_same_payment_at_once_cannot_exceed_its_remaining_amount(
    fresh_task_service: Service,
) -> None:
    svc = fresh_task_service
    # Given FC-00038 and FC-00001 waiting on TXN-000001 (remaining 424.05)
    # When both are initiated at the same moment for 424.05
    a, b = run_parallel(
        [
            lambda: svc.initiate("FC-00038", "TXN-000001", "424.05"),
            lambda: svc.initiate("FC-00001", "TXN-000001", "424.05"),
        ]
    )
    # Then exactly one chargeback is recorded, the other is refused and stays waiting
    assert sorted([a.status_code, b.status_code]) == [303, 422]
    loser, loser_id = (b, "FC-00001") if a.status_code == 303 else (a, "FC-00038")
    assert "amount is greater than the remaining 0.00" in text_of(loser.text)
    assert loser_id in svc.waiting_ids()
    assert text_of(svc.processed_html()).count("chargeback initiated manually") == 1


# ---------------------------------------------------------------- response time


@pytest.mark.scenario("manual-review/page-response-time/pages-with-large-files")
def test_every_page_and_a_decision_answer_within_one_second_with_large_files(
    large_service: Service,
) -> None:
    # Given 1 000 complaints and 10 000 payments loaded (every 10th complaint waits)
    waiting = large_service.waiting_ids()
    assert len(waiting) == 100
    timings: dict[str, float] = {}
    for label, path in {
        "waiting tab": "/",
        "processed tab": "/processed",
        "complaint screen": f"/complaints/{waiting[0]}",
    }.items():
        # When the operator opens each page
        t0 = time.perf_counter()
        r = large_service.get(path)
        timings[label] = time.perf_counter() - t0
        assert r.status_code == 200, label
    # And answers a decision
    t0 = time.perf_counter()
    r = large_service.cancel(waiting[1], "large file check")
    timings["decision"] = time.perf_counter() - t0
    assert r.status_code == 303
    # Then each is within 1 second
    assert all(t < 1.0 for t in timings.values()), timings
    assert len(complaint_links(large_service.get("/processed").text)) >= 900
