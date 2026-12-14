"""Loading the two spreadsheets at start-up: valid, unusable and refused files."""

from __future__ import annotations

from pathlib import Path

import harness
import pytest
from harness import (
    COMPLAINT_COLUMNS,
    PAYMENT_COLUMNS,
    TASK_COMPLAINTS,
    TASK_PAYMENTS,
    Files,
    Service,
    Starter,
    complaint_row,
    payment_row,
    run_expecting_exit,
    text_of,
    write_xlsx,
)


def _problems(logs: str) -> list[dict[str, str]]:
    return [e for e in harness.parse_log(logs) if e["event"] == "input_problem"]


@pytest.mark.scenario("file-loading/load-files-at-start-up/example-files-from-the-task")
def test_task_files_load_500_payments_and_100_complaint_rows_and_open_the_screen(
    task_service: Service,
) -> None:
    # Given the service started with PSP_Transactions.xlsx and Fraud_Complaints.xlsx
    # Then the log says 500 payments and 100 complaint rows were loaded
    loaded = task_service.events("files_loaded")
    assert len(loaded) == 1
    assert loaded[0]["payments"] == "500" and loaded[0]["complaint_rows"] == "100"
    # And processing finished (`startup_done` logged) and the screen is open
    assert len(task_service.events("startup_done")) == 1
    assert task_service.get("/").status_code == 200


@pytest.mark.scenario("file-loading/load-files-at-start-up/restart-with-new-files")
def test_restart_with_a_new_complaints_file_shows_only_the_new_complaints(
    start: Starter, files: Files
) -> None:
    # Given a first run on the task's files, which is then stopped
    first = start()
    assert "FC-00100" in first.processed_html()
    first.remove()
    # When it is started again with a different complaints file (one clean, one wrong amount)
    p, c = files(
        [payment_row(1), payment_row(2)],
        [complaint_row(1), complaint_row(2, disputed_amount=50.0)],
    )
    second = start(p, c)
    # Then only the new complaints are shown, each processed as if for the first time
    assert second.waiting_ids() == ["FC-00002"]
    processed = text_of(second.processed_html())
    assert "FC-00001" in processed and "chargeback initiated automatically" in processed
    assert "FC-00100" not in processed
    assert second.page("FC-00100").status_code == 404


@pytest.mark.scenario("file-loading/reject-unusable-files/missing-file")
def test_missing_complaints_file_refuses_to_start_and_says_not_found() -> None:
    # Given the complaints file does not exist at COMPLAINTS_FILE
    code, logs = run_expecting_exit(TASK_PAYMENTS, None)
    # Then the service exits with an error naming the complaints file and "not found"
    assert code != 0
    problems = _problems(logs)
    assert any(
        "complaints.xlsx" in p["file"] and "not found" in p["detail"].lower() for p in problems
    ), logs


@pytest.mark.scenario("file-loading/reject-unusable-files/not-a-spreadsheet")
def test_text_file_named_as_spreadsheet_refuses_to_start_and_says_cannot_be_read(
    tmp_path: Path,
) -> None:
    # Given the payments file is a text file with a spreadsheet name
    fake = tmp_path / "payments.xlsx"
    fake.write_text("this is not a spreadsheet\n")
    # When the service starts
    code, logs = run_expecting_exit(fake, TASK_COMPLAINTS)
    # Then it exits with an error naming the payments file and saying it cannot be read
    assert code != 0
    assert any(
        "payments.xlsx" in p["file"] and "cannot be read" in p["detail"].lower()
        for p in _problems(logs)
    ), logs


@pytest.mark.scenario("file-loading/reject-unusable-files/empty-rows-at-the-end")
def test_three_empty_rows_after_the_last_complaint_are_ignored(
    start: Starter, files: Files
) -> None:
    # Given a complaints file with three fully empty rows after its last complaint
    p, c = files([payment_row(1)], [complaint_row(1)], trailing_empty_rows=3)
    # When the service starts
    svc = start(p, c)
    # Then it starts and only the real complaint is processed
    assert svc.events("files_loaded")[0]["complaint_rows"] == "1"
    assert "FC-00001" in svc.processed_html()
    assert svc.waiting_ids() == []


@pytest.mark.scenario("file-loading/reject-unusable-files/no-complaints")
def test_header_only_complaints_file_starts_with_both_tabs_empty(
    start: Starter, files: Files
) -> None:
    # Given a complaints file with only the header row
    p, c = files([payment_row(1)], [])
    # When the service starts
    svc = start(p, c)
    # Then both tabs are empty and the waiting tab says so
    waiting = svc.get("/")
    processed = svc.get("/processed")
    assert waiting.status_code == 200 and processed.status_code == 200
    assert "no complaints are waiting" in text_of(waiting.text).lower()
    assert harness.complaint_links(waiting.text) == []
    assert harness.complaint_links(processed.text) == []


@pytest.mark.scenario("file-loading/reject-unusable-files/spaces-around-values")
def test_spaces_around_a_merchant_name_do_not_make_it_differ(start: Starter, files: Files) -> None:
    # Given complaint merchant " Pixel Grove " and payment merchant "Pixel Grove"
    p, c = files(
        [payment_row(1, merchant_name="Pixel Grove")],
        [complaint_row(1, merchant_name=" Pixel Grove ")],
    )
    # When the service starts
    svc = start(p, c)
    # Then the names are equal: the complaint is charged back automatically
    text = text_of(svc.page("FC-00001").text)
    assert "chargeback initiated automatically" in text
    assert "merchant differs" not in text


@pytest.mark.scenario("file-loading/reject-unusable-files/extra-column-ignored")
def test_extra_complaints_column_is_ignored(tmp_path: Path, start: Starter) -> None:
    # Given a complaints file with an additional column `comment`
    p = write_xlsx(tmp_path / "payments.xlsx", PAYMENT_COLUMNS, [payment_row(1)])
    c = write_xlsx(
        tmp_path / "complaints.xlsx",
        COMPLAINT_COLUMNS,
        [complaint_row(1)],
        extra_columns={"comment": "ignore me"},
    )
    # When the service starts
    svc = start(p, c)
    # Then it starts, processes the complaint, and the extra column is not shown
    assert "chargeback initiated automatically" in text_of(svc.page("FC-00001").text)
    assert "ignore me" not in svc.page("FC-00001").text


@pytest.mark.scenario("file-loading/required-payment-columns/missing-payment-column")
def test_payments_file_without_status_column_refuses_to_start_naming_it(tmp_path: Path) -> None:
    # Given a payments file without the `status` column
    columns = [c for c in PAYMENT_COLUMNS if c != "status"]
    p = write_xlsx(tmp_path / "payments.xlsx", columns, [payment_row(1)])
    c = write_xlsx(tmp_path / "complaints.xlsx", COMPLAINT_COLUMNS, [complaint_row(1)])
    # When the service starts
    code, logs = run_expecting_exit(p, c)
    # Then it exits with an error naming the payments file and the column
    assert code != 0
    assert any(
        "payments.xlsx" in e["file"] and e.get("column") == "status" for e in _problems(logs)
    ), logs


@pytest.mark.scenario("file-loading/required-complaint-columns/missing-complaint-column")
def test_complaints_file_without_disputed_amount_refuses_to_start_naming_it(tmp_path: Path) -> None:
    # Given a complaints file without the `disputed_amount` column
    columns = [c for c in COMPLAINT_COLUMNS if c != "disputed_amount"]
    p = write_xlsx(tmp_path / "payments.xlsx", PAYMENT_COLUMNS, [payment_row(1)])
    c = write_xlsx(tmp_path / "complaints.xlsx", columns, [complaint_row(1)])
    # When the service starts
    code, logs = run_expecting_exit(p, c)
    # Then it exits with an error naming the complaints file and the column
    assert code != 0
    assert any(
        "complaints.xlsx" in e["file"] and e.get("column") == "disputed_amount"
        for e in _problems(logs)
    ), logs


@pytest.mark.scenario("file-loading/reject-invalid-rows/all-errors-reported-at-once")
def test_invalid_rows_of_both_files_are_all_reported_in_one_refused_start(tmp_path: Path) -> None:
    # Given payments with amount "abc" in spreadsheet row 3 and complaints with an empty
    # card_token in spreadsheet row 9 (row 1 is the header)
    payments = [payment_row(n) for n in range(1, 11)]
    payments[1]["amount"] = "abc"
    complaints = [complaint_row(n) for n in range(1, 11)]
    complaints[7]["card_token"] = None
    p = write_xlsx(tmp_path / "payments.xlsx", PAYMENT_COLUMNS, payments)
    c = write_xlsx(tmp_path / "complaints.xlsx", COMPLAINT_COLUMNS, complaints)
    # When the service starts
    code, logs = run_expecting_exit(p, c)
    # Then it exits with an error and the log lists both problems with file, row and column
    assert code != 0
    problems = _problems(logs)
    assert any(
        "payments.xlsx" in e["file"] and e["row"] == "3" and e["column"] == "amount"
        for e in problems
    ), logs
    assert any(
        "complaints.xlsx" in e["file"] and e["row"] == "9" and e["column"] == "card_token"
        for e in problems
    ), logs
    refused = [e for e in harness.parse_log(logs) if e["event"] == "startup_refused"]
    assert refused and refused[0]["problems"] == "2"


@pytest.mark.scenario(
    "file-loading/skip-identical-duplicate-complaint-rows/duplicate-row-in-the-task-data"
)
def test_duplicate_row_of_fc_00002_is_processed_once_and_shown_as_skipped(
    task_service: Service,
) -> None:
    # Given FC-00002 twice in identical rows of the task's complaints file
    # When the operator opens the processed tab
    text = text_of(task_service.processed_html())
    # Then FC-00002 has its one automatic chargeback and one extra "duplicate row skipped" entry
    assert text.count("duplicate row skipped") == 1
    assert text.count("FC-00002") == 2
    assert text_of(task_service.page("FC-00002").text).count("CB-") == 1


@pytest.mark.scenario("file-loading/start-up-time/large-files")
def test_ten_thousand_payments_and_a_thousand_complaints_are_shown_within_5_seconds(
    large_service: Service,
) -> None:
    # Given 10 000 valid payments and 1 000 valid complaints (see the large_service fixture)
    # When the service started (from `docker run` until GET / answered 200)
    # Then the screen is available within 5 seconds of start
    loaded = large_service.events("files_loaded")[0]
    assert loaded["payments"] == "10000" and loaded["complaint_rows"] == "1000"
    assert large_service.start_seconds < 5.0
    assert large_service.get("/").status_code == 200
