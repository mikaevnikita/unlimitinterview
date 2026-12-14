"""Start-up processing of complaints and the automatic decisions (black-box, through HTTP)."""

from __future__ import annotations

from pathlib import Path

import pytest
from harness import (
    CHARGEBACK_REF,
    WAITING_TASK_IDS,
    Files,
    Service,
    Starter,
    complaint_links,
    complaint_row,
    entries,
    offers_cancel,
    offers_chargeback,
    payment_row,
    remaining_after,
    text_of,
)


def _processed_text(svc: Service) -> str:
    return text_of(svc.processed_html())


@pytest.mark.scenario(
    "complaint-processing/process-complaints-once-at-start-up/example-from-the-task-data"
)
def test_task_data_gives_82_automatic_16_waiting_1_withdrawn_1_duplicate(
    task_service: Service,
) -> None:
    # Given the service started with the task's two files and a refusal share of 0 %
    # When the operator opens both tabs
    waiting = task_service.waiting_ids()
    processed = _processed_text(task_service)
    # Then 16 complaints wait, the listed ones
    assert sorted(waiting) == sorted(WAITING_TASK_IDS)
    # And 82 got an automatic chargeback, FC-00037 is withdrawn, one duplicate of FC-00002 skipped
    assert processed.count("chargeback initiated automatically") == 82
    withdrawn = entries(task_service.processed_html(), "FC-00037")
    assert len(withdrawn) == 1 and "closed: withdrawn" in withdrawn[0]
    assert processed.count("closed: withdrawn") == 1
    # the duplicate row of FC-00002 is its own entry; the other FC-00002 entry is its chargeback
    assert processed.count("duplicate row skipped") == 1
    assert processed.count("FC-00002") == 2
    first, second = sorted(
        entries(task_service.processed_html(), "FC-00002"),
        key=lambda e: "duplicate row skipped" in e,
    )
    assert "chargeback initiated automatically" in first and "duplicate row skipped" not in first
    assert "duplicate row skipped" in second and "chargeback initiated" not in second


@pytest.mark.scenario(
    "complaint-processing/process-complaints-once-at-start-up/screen-available-during-processing"
)
def test_screen_answers_while_processing_runs_and_a_waiting_complaint_can_be_cancelled(
    start: Starter, large_files: tuple[Path, Path]
) -> None:
    """Timing limit: how much is processed when the first page is served depends on the machine.

    Large files make the window as long as the generator allows, but it can be empty on a fast
    machine. So the test asserts only what holds in every case: the first answer is 200 and the
    two tabs are consistent (no complaint on both, none unknown, none repeated); once
    `startup_done` is logged the tabs are complete (900 processed, 100 waiting); a waiting
    complaint is cancelled with 303 (inside the window when the timing allows, else right after)
    and ends once on the processed tab, never back on the waiting one. Whether the window was
    seen is not asserted.
    """
    # Given a start with 10 000 payments and 1 000 complaints; return when GET / answers 200
    svc = start(*large_files, wait_done=False)
    done_before = bool(svc.events("startup_done"))
    # When the operator opens both tabs (the very first answer already was 200)
    waiting_page = svc.get("/")
    processed_page = svc.get("/processed")
    assert waiting_page.status_code == 200 and processed_page.status_code == 200
    # Then the page lists only complaints processed so far, consistently
    everything = {f"FC-{n:05d}" for n in range(1, 1001)}
    waiting = complaint_links(waiting_page.text)
    processed = complaint_links(processed_page.text)
    assert set(waiting) <= everything and set(processed) <= everything
    assert not set(waiting) & set(processed)  # nothing moves between the tabs without a decision
    assert len(waiting) + len(processed) <= 1000
    if done_before:
        assert len(waiting) == 100 and len(processed) == 900
    # And a complaint listed as waiting can be cancelled at once (or FC-00010 after the end)
    target = waiting[0] if waiting else "FC-00010"
    if not waiting:
        svc.wait_done()
    r = svc.cancel(target, "cancelled while processing")
    assert r.status_code == 303 and r.headers["location"] == f"/complaints/{target}"
    # When processing has ended
    svc.wait_done()
    # Then everything is processed exactly once: 100 waiting less the cancelled one
    final_waiting = svc.waiting_ids()
    final_processed = complaint_links(svc.processed_html())
    assert len(final_waiting) == 99 and target not in final_waiting
    assert final_processed.count(target) == 1 and len(final_processed) == 901
    assert not set(final_waiting) & set(final_processed)


@pytest.mark.scenario("complaint-processing/initiate-chargeback-automatically/clean-complaint")
def test_clean_complaint_gets_an_automatic_chargeback_with_a_network_reference(
    task_service: Service,
) -> None:
    # Given the task data, where FC-00100 matches settled TXN-000053 (USD 420.68) and agrees
    # When the operator opens FC-00100 and the processed tab
    page = task_service.page("FC-00100")
    text = text_of(page.text)
    # Then it shows the outcome, the amount, the payment and a network reference
    assert page.status_code == 200
    assert "chargeback initiated automatically" in text
    assert "420.68" in text and "USD" in text and "TXN-000053" in text
    assert CHARGEBACK_REF.search(text)
    assert "FC-00100" in _processed_text(task_service)
    assert not offers_chargeback(page.text) and not offers_cancel(page.text)


@pytest.mark.scenario(
    "complaint-processing/initiate-chargeback-automatically/all-failed-conditions-are-listed"
)
def test_two_complaints_with_a_wrong_amount_on_one_payment_list_both_reasons(
    task_service: Service,
) -> None:
    # Given FC-00027 and FC-00040, both on TXN-000027 (402.53) and each disputing 201.26
    for cid in ("FC-00027", "FC-00040"):
        # When the operator opens the complaint
        text = text_of(task_service.page(cid).text)
        # Then it waits with both reasons
        assert "amount differs" in text
        assert "several complaints for one payment" in text
        assert cid in task_service.waiting_ids()


@pytest.mark.scenario("complaint-processing/close-withdrawn-complaints/withdrawn-complaint")
def test_withdrawn_complaint_is_closed_without_a_chargeback(task_service: Service) -> None:
    # Given FC-00037 with reason WITHDRAWN in the task data
    text = text_of(task_service.page("FC-00037").text)
    # Then it is closed: withdrawn, with no chargeback reference, and listed as processed
    assert "closed: withdrawn" in text
    assert not CHARGEBACK_REF.search(text)
    assert "FC-00037" not in task_service.waiting_ids()
    assert "FC-00037" in _processed_text(task_service)


@pytest.mark.scenario(
    "complaint-processing/close-withdrawn-complaints/withdrawn-complaint-does-not-block-another"
)
def test_withdrawn_complaint_does_not_block_a_clean_complaint_on_the_same_payment(
    start: Starter, files: Files
) -> None:
    # Given one settled payment, one withdrawn and one clean complaint on it
    p, c = files(
        [payment_row(1)],
        [
            complaint_row(1, complaint_id="FC-00001", reason="WITHDRAWN"),
            complaint_row(1, complaint_id="FC-00002"),
        ],
    )
    # When the service starts
    svc = start(p, c)
    # Then the clean complaint is charged back automatically and nothing waits
    (row,) = entries(svc.processed_html(), "FC-00002")
    assert "chargeback initiated automatically" in row and "100.00" in row and "USD" in row
    assert "closed: withdrawn" in text_of(svc.page("FC-00001").text)
    assert svc.waiting_ids() == []


@pytest.mark.scenario("complaint-processing/simulated-card-network/refused-automatic-chargeback")
def test_refused_automatic_chargeback_waits_and_records_no_chargeback(
    start: Starter, files: Files
) -> None:
    # Given a clean complaint and a network that refuses every chargeback
    p, c = files([payment_row(1)], [complaint_row(1)])
    svc = start(p, c, refusal="100")
    # When the operator opens the complaint
    page = svc.page("FC-00001")
    text = text_of(page.text)
    # Then it waits with the reason, no chargeback reference exists, and the payment is untouched
    assert svc.waiting_ids() == ["FC-00001"]
    assert "network refused the chargeback" in text
    assert not CHARGEBACK_REF.search(text)
    assert remaining_after(text, "TXN-000001") == "100.00 USD"  # payment untouched
    assert "FC-00001" not in text_of(svc.processed_html())


@pytest.mark.scenario("complaint-processing/simulated-card-network/refusal-share-0")
def test_refusal_share_0_accepts_every_chargeback(task_service: Service) -> None:
    # Given the task data with the refusal share set to 0 %
    # Then no complaint waits because the network refused, and all 82 clean ones are charged back
    waiting_text = text_of(task_service.get("/").text)
    assert "network refused the chargeback" not in waiting_text
    assert _processed_text(task_service).count("chargeback initiated automatically") == 82


@pytest.mark.scenario("complaint-processing/simulated-card-network/refusal-share-100")
def test_refusal_share_100_refuses_every_chargeback(start: Starter) -> None:
    # Given the task data with the refusal share set to 100 %
    svc = start(refusal="100")
    # Then no automatic chargeback exists; the 82 clean complaints wait with the refusal reason
    waiting = svc.get("/")
    assert text_of(waiting.text).count("network refused the chargeback") == 82
    assert len(svc.waiting_ids()) == 16 + 82
    assert "chargeback initiated automatically" not in _processed_text(svc)


@pytest.mark.scenario("complaint-processing/simulated-card-network/same-seed-same-result")
def test_same_seed_and_share_give_the_same_outcomes_twice(start: Starter) -> None:
    # Given two starts with the same files, share 50 % and the same seed
    first = start(refusal="50", seed="4242")
    second = start(refusal="50", seed="4242")
    # Then the same complaints are waiting, and the share really refused some but not all
    ids = first.waiting_ids()
    assert ids == second.waiting_ids()
    refused = text_of(first.get("/").text).count("network refused the chargeback")
    assert 0 < refused < 82


@pytest.mark.scenario("complaint-processing/simulated-card-network/default-seed-repeats")
def test_default_seed_gives_the_same_refusals_twice(start: Starter) -> None:
    # Given two starts with the task data and neither share nor seed set
    first = start(refusal=None)
    second = start(refusal=None)
    # Then the same complaints were refused both times, with the default seed in the log
    assert first.waiting_ids() == second.waiting_ids()
    done = first.events("startup_done")[0]
    assert done["seed"] == "20261214"


@pytest.mark.scenario("complaint-processing/simulated-card-network/default-share")
def test_default_refusal_share_is_10_percent(start: Starter) -> None:
    # Given a start without NETWORK_REFUSAL_PERCENT
    svc = start(refusal=None)
    # Then the start-up log line says 10 %
    done = svc.events("startup_done")[0]
    assert float(done["refusal_percent"]) == 10.0


@pytest.mark.scenario("complaint-processing/simulated-card-network/invalid-share")
def test_refusal_share_150_refuses_to_start_and_names_the_setting() -> None:
    from harness import TASK_COMPLAINTS, TASK_PAYMENTS, run_expecting_exit

    # Given NETWORK_REFUSAL_PERCENT=150
    code, logs = run_expecting_exit(
        TASK_PAYMENTS, TASK_COMPLAINTS, env={"NETWORK_REFUSAL_PERCENT": "150"}
    )
    # Then the service exits with an error and the message names the setting
    assert code != 0
    assert "NETWORK_REFUSAL_PERCENT" in logs
