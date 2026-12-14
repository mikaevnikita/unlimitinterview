"""Black-box harness: starts the service image with `docker run`, talks to it over HTTP only.

Nothing here imports the service package. State the pages do not show is read from the
container's own log (`docker logs`), which is part of its public behaviour (design.md ->
Observability).
"""

from __future__ import annotations

import html as html_lib
import os
import re
import shutil
import subprocess
import time
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import openpyxl
from openpyxl.workbook import Workbook

ROOT = Path(__file__).resolve().parent.parent
IMAGE = os.environ.get("SERVICE_IMAGE", "chargebacks:local")
LABEL = "autotests=chargebacks"
TASK_PAYMENTS = ROOT / "PSP_Transactions.xlsx"
TASK_COMPLAINTS = ROOT / "Fraud_Complaints.xlsx"
READY_TIMEOUT_S = float(os.environ.get("AUTOTEST_READY_TIMEOUT", "30"))
DONE_TIMEOUT_S = float(os.environ.get("AUTOTEST_DONE_TIMEOUT", "60"))

PAYMENT_COLUMNS = [
    "transaction_id", "merchant_order_id", "acquirer_reference", "transaction_time_utc",
    "merchant_name", "card_token", "card_scheme", "cardholder_name", "cardholder_email",
    "cardholder_phone", "amount", "currency", "status", "refunded_amount", "charged_back_amount",
]  # fmt: skip
COMPLAINT_COLUMNS = [
    "complaint_id", "received_time_utc", "transaction_id", "acquirer_reference",
    "purchase_date_utc", "merchant_name", "card_token", "disputed_amount", "currency",
    "reason", "notes",
]  # fmt: skip

# The 16 complaints the task data leaves waiting (refusal share 0), oldest received first.
WAITING_TASK_IDS = [
    "FC-00029", "FC-00033", "FC-00021", "FC-00032", "FC-00025", "FC-00027", "FC-00038",
    "FC-00040", "FC-00036", "FC-00001", "FC-00022", "FC-00031", "FC-00024", "FC-00023",
    "FC-00026", "FC-00028",
]  # fmt: skip


DOCKER = shutil.which("docker") or "docker"


def docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [DOCKER, *args], capture_output=True, text=True, timeout=timeout, check=False
    )


def remove_labelled_containers() -> None:
    ids = docker("ps", "-aq", "--filter", f"label={LABEL}").stdout.split()
    if ids:
        docker("rm", "-f", *ids)


def image_exists() -> bool:
    return docker("image", "inspect", IMAGE).returncode == 0


# ---------------------------------------------------------------- spreadsheet writers


def payment_row(n: int, **over: object) -> dict[str, Any]:
    """A valid SETTLED payment number n (USD 100.00) with unique identifiers."""
    row: dict[str, Any] = {
        "transaction_id": f"TXN-{n:06d}",
        "merchant_order_id": f"ORD-{10000 + n}",
        "acquirer_reference": f"ARN-{800000000 + n}",
        "transaction_time_utc": "2026-10-01 10:00:00",
        "merchant_name": "Test Shop",
        "card_token": "CARD-0001",
        "card_scheme": "VISA",
        "cardholder_name": f"Pat{n} Tester{n}",
        "cardholder_email": f"pat{n}@example.org",
        "cardholder_phone": f"+4477009{n:05d}",
        "amount": 100.0,
        "currency": "USD",
        "status": "SETTLED",
        "refunded_amount": 0,
        "charged_back_amount": 0,
    }
    row.update(over)
    return row


def complaint_row(n: int, **over: object) -> dict[str, Any]:
    """A clean complaint FC-n for payment n (as built by payment_row), matched by both ids."""
    row: dict[str, Any] = {
        "complaint_id": f"FC-{n:05d}",
        "received_time_utc": "2026-10-10 10:00:00",
        "transaction_id": f"TXN-{n:06d}",
        "acquirer_reference": f"ARN-{800000000 + n}",
        "purchase_date_utc": "2026-10-01",
        "merchant_name": "Test Shop",
        "card_token": "CARD-0001",
        "disputed_amount": 100.0,
        "currency": "USD",
        "reason": "UNRECOGNIZED_TRANSACTION",
        "notes": f"note {n}",
    }
    row.update(over)
    return row


def write_xlsx(
    path: Path,
    columns: list[str],
    rows: Iterable[Mapping[str, Any]],
    *,
    trailing_empty_rows: int = 0,
    extra_columns: Mapping[str, Any] | None = None,
) -> Path:
    """Write a one-sheet workbook: header, the rows, then fully empty (styled) rows."""
    cols = list(columns) + list((extra_columns or {}).keys())
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(cols)
    last = 1
    for r in rows:
        values = {**(extra_columns or {}), **r}
        ws.append([values.get(c) for c in cols])
        last += 1
    for i in range(trailing_empty_rows):
        for c in range(1, len(cols) + 1):
            ws.cell(row=last + 1 + i, column=c).number_format = "@"
    wb.save(path)
    return path


def write_large(
    pay_path: Path, comp_path: Path, payments: int = 10_000, complaints: int = 1_000
) -> None:
    """10 000 payments and 1 000 complaints; every 10th complaint disputes a wrong amount."""
    wb_p: Workbook = openpyxl.Workbook(write_only=True)
    ws_p = wb_p.create_sheet()
    ws_p.append(PAYMENT_COLUMNS)
    for n in range(1, payments + 1):
        p = payment_row(n)
        ws_p.append([p[c] for c in PAYMENT_COLUMNS])
    wb_p.save(pay_path)
    wb_c: Workbook = openpyxl.Workbook(write_only=True)
    ws_c = wb_c.create_sheet()
    ws_c.append(COMPLAINT_COLUMNS)
    for n in range(1, complaints + 1):
        c = complaint_row(n, disputed_amount=50.0 if n % 10 == 0 else 100.0)
        ws_c.append([c[k] for k in COMPLAINT_COLUMNS])
    wb_c.save(comp_path)


# ---------------------------------------------------------------- log and html helpers

_KV = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\S*)')


def parse_log(text: str) -> list[dict[str, str]]:
    """Every key=value log line that has an `event` field, as a dict (quotes removed)."""
    out: list[dict[str, str]] = []
    for line in text.splitlines():
        fields = {}
        for key, value in _KV.findall(line):
            fields[key] = value[1:-1].replace('\\"', '"') if value.startswith('"') else value
        if "event" in fields:
            out.append(fields)
    return out


def text_of(html: str) -> str:
    """Visible text of a page: scripts and styles dropped, tags removed, entities decoded."""
    no_code = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", no_code)).split())


def complaint_links(html: str) -> list[str]:
    """Complaint IDs linked from a tab, in page order, without repeats."""
    seen: list[str] = []
    for cid in re.findall(r'href="/complaints/([^"/?#]+)"', html):
        if cid not in seen:
            seen.append(cid)
    return seen


def input_value(html: str, name: str) -> str | None:
    """The `value` of the form input called `name` (empty string when none); None when absent."""
    for tag in re.findall(r"<input\b[^>]*>", html, flags=re.I):
        if re.search(rf'name="{re.escape(name)}"', tag):
            m = re.search(r'value="([^"]*)"', tag)
            return html_lib.unescape(m.group(1)) if m else ""
    return None


def offers_chargeback(html: str) -> bool:
    return re.search(r'action="[^"]*/chargeback"', html) is not None


def offers_cancel(html: str) -> bool:
    return re.search(r'action="[^"]*/cancel"', html) is not None


CHARGEBACK_REF = re.compile(r"\bCB-\d{6}\b")


# ---------------------------------------------------------------- the service container


class StartRefusedError(Exception):
    def __init__(self, code: int, logs: str) -> None:
        super().__init__(f"container exited with {code} before it was ready:\n{logs[-2000:]}")
        self.code = code
        self.logs = logs


@dataclass
class Service:
    name: str
    base_url: str
    start_seconds: float = 0.0
    observations: list[tuple[str, int, str]] = field(default_factory=list)

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, timeout=5.0, follow_redirects=False)

    def get(self, path: str, **kw: object) -> httpx.Response:
        with self.client() as c:
            return c.get(path, **kw)

    def post(self, path: str, data: object = None, **kw: object) -> httpx.Response:
        with self.client() as c:
            return c.post(path, data=data, **kw)

    def logs(self) -> str:
        p = docker("logs", self.name)
        return p.stdout + p.stderr

    def events(self, name: str | None = None) -> list[dict[str, str]]:
        lines = parse_log(self.logs())
        return [e for e in lines if name is None or e["event"] == name]

    def wait_done(self, timeout: float = DONE_TIMEOUT_S) -> dict[str, str]:
        """Wait (bounded) until the `startup_done` log line: processing of all complaints ended.

        Raises StartRefusedError when the container exits first, AssertionError on timeout.
        """
        deadline = time.perf_counter() + timeout
        while True:
            done = self.events("startup_done")
            if done:
                return done[0]
            if not _is_running(self.name):
                code = int(docker("inspect", "-f", "{{.State.ExitCode}}", self.name).stdout)
                raise StartRefusedError(code, self.logs())
            if time.perf_counter() >= deadline:
                raise AssertionError(f"no startup_done within {timeout}s:\n{self.logs()[-1500:]}")
            time.sleep(0.1)

    def waiting_ids(self) -> list[str]:
        return complaint_links(self.get("/").text)

    def processed_html(self) -> str:
        return self.get("/processed").text

    def page(self, complaint_id: str) -> httpx.Response:
        return self.get(f"/complaints/{complaint_id}")

    def initiate(
        self, complaint_id: str, transaction_id: str, amount: str, **kw: object
    ) -> httpx.Response:
        return self.post(
            f"/complaints/{complaint_id}/chargeback",
            data={"transaction_id": transaction_id, "amount": amount},
            **kw,
        )

    def cancel(self, complaint_id: str, comment: str, **kw: object) -> httpx.Response:
        return self.post(f"/complaints/{complaint_id}/cancel", data={"comment": comment}, **kw)

    def remove(self) -> None:
        docker("rm", "-f", self.name)


Starter = Callable[..., Service]
Files = Callable[..., tuple[Path, Path]]


def _run_container(
    payments: Path | None,
    complaints: Path | None,
    env: Mapping[str, str | None],
) -> str:
    name = f"cbt-{uuid.uuid4().hex[:12]}"
    cmd = ["run", "-d", "--name", name, "--label", LABEL, "-p", "127.0.0.1::8000"]
    full_env: dict[str, str | None] = {
        "PAYMENTS_FILE": "/data/payments.xlsx",
        "COMPLAINTS_FILE": "/data/complaints.xlsx",
        **env,
    }
    for key, value in full_env.items():
        if value is not None:
            cmd += ["-e", f"{key}={value}"]
    if payments is not None:
        cmd += ["-v", f"{payments}:/data/payments.xlsx:ro"]
    if complaints is not None:
        cmd += ["-v", f"{complaints}:/data/complaints.xlsx:ro"]
    cmd.append(IMAGE)
    p = docker(*cmd)
    if p.returncode != 0:
        raise RuntimeError(f"docker run failed: {p.stderr}")
    return name


def _published_url(name: str) -> str:
    out = docker("port", name, "8000/tcp").stdout.split()
    if not out:
        raise RuntimeError(f"no published port for {name}")
    return f"http://127.0.0.1:{out[0].rsplit(':', 1)[1]}"


def _is_running(name: str) -> bool:
    return docker("inspect", "-f", "{{.State.Running}}", name).stdout.strip() == "true"


def start_service(
    payments: Path | None = TASK_PAYMENTS,
    complaints: Path | None = TASK_COMPLAINTS,
    *,
    refusal: str | None = "0",
    seed: str | None = None,
    env: Mapping[str, str | None] | None = None,
    wait: bool = True,
    wait_done: bool = True,
) -> Service:
    """Start the image with the files mounted read-only; wait until `GET /` answers 200.

    With `wait_done` (default) also wait, with a timeout, for the `startup_done` log line, so
    every complaint is processed when this returns. `wait_done=False` returns as soon as the
    screen answers (processing may still run). `refusal` and `seed` set NETWORK_REFUSAL_PERCENT
    and NETWORK_SEED when not None, so a test can leave them unset. The answers to `GET /` seen
    while waiting are kept in `Service.observations`. Raises StartRefusedError when the container
    exits before it is ready.
    """
    merged: dict[str, str | None] = dict(env or {})
    if refusal is not None:
        merged.setdefault("NETWORK_REFUSAL_PERCENT", refusal)
    if seed is not None:
        merged.setdefault("NETWORK_SEED", seed)
    t0 = time.perf_counter()
    name = _run_container(payments, complaints, merged)
    svc = Service(name=name, base_url="")
    try:
        if not _is_running(name):
            code = int(docker("inspect", "-f", "{{.State.ExitCode}}", name).stdout)
            raise StartRefusedError(code, svc.logs())
        svc.base_url = _published_url(name)
        if wait:
            _wait_ready(svc, t0)
            if wait_done:
                svc.wait_done()
    except BaseException:
        svc.remove()
        raise
    return svc


def _wait_ready(svc: Service, t0: float) -> None:
    """Poll `GET /` until it answers 200 (bounded by READY_TIMEOUT_S, a loop over an external
    process: there is nothing to subscribe to)."""
    deadline = t0 + READY_TIMEOUT_S
    with httpx.Client(base_url=svc.base_url, timeout=2.0) as c:
        while time.perf_counter() < deadline:
            try:
                page = c.get("/")
                svc.observations.append(("/", page.status_code, page.text[:200]))
                if page.status_code == 200:
                    svc.start_seconds = time.perf_counter() - t0
                    return
            except httpx.TransportError:
                svc.observations.append(("connect", 0, ""))
                if not _is_running(svc.name):
                    code = int(docker("inspect", "-f", "{{.State.ExitCode}}", svc.name).stdout)
                    raise StartRefusedError(code, svc.logs()) from None
            time.sleep(0.05)
    raise TimeoutError(f"GET / not 200 within {READY_TIMEOUT_S}s:\n{svc.logs()[-2000:]}")


def run_expecting_exit(
    payments: Path | None,
    complaints: Path | None,
    *,
    env: Mapping[str, str | None] | None = None,
    timeout: float = 30,
) -> tuple[int, str]:
    """Start the container, wait for it to exit (start refused), return (exit code, logs).

    The container is always removed. Fails when it is still running after `timeout` seconds.
    """
    name = _run_container(payments, complaints, env or {})
    try:
        w = docker("wait", name, timeout=timeout)
        code = int(w.stdout.strip())
        logs = docker("logs", name)
        return code, logs.stdout + logs.stderr
    finally:
        docker("rm", "-f", name)


def run_parallel(calls: list[Callable[[], Any]], timeout: float = 5.0) -> list:
    """Run the callables at the same moment in threads; join each with a timeout.

    Returns their results in order. Fails when a thread is still alive after `timeout` seconds
    or raised.
    """
    import threading

    barrier = threading.Barrier(len(calls))
    results: list[Any] = [None] * len(calls)
    errors: list[BaseException] = []

    def worker(i: int, fn: Callable[[], Any]) -> None:
        try:
            barrier.wait(timeout=timeout)
            results[i] = fn()
        except BaseException as exc:  # reported below, never swallowed
            errors.append(exc)

    threads = [
        threading.Thread(target=worker, args=(i, fn), daemon=True) for i, fn in enumerate(calls)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout)
    assert not any(t.is_alive() for t in threads), "a concurrent request did not finish in time"
    assert not errors, errors
    return results


def await_event(
    svc: Service, name: str, predicate: Callable[[dict[str, str]], bool], timeout: float = 3.0
) -> dict[str, str]:
    """The first log event `name` for which predicate(event) holds, waiting up to `timeout` s.

    Log lines of a request may land a moment after its response; this is the only wait.
    """
    deadline = time.perf_counter() + timeout
    while True:
        for e in svc.events(name):
            if predicate(e):
                return e
        if time.perf_counter() >= deadline:
            raise AssertionError(
                f"no {name} log event matched within {timeout}s:\n{svc.logs()[-1500:]}"
            )
        time.sleep(0.1)


def row_segments(html: str, ids: list[str]) -> dict[str, str]:
    """Text of each complaint's row on a tab: from its first link to the next complaint's link."""
    starts = {}
    for cid in ids:
        i = html.find(f'href="/complaints/{cid}"')
        assert i >= 0, f"{cid} not on the page"
        starts[cid] = i
    order = sorted(starts, key=starts.__getitem__)
    out = {}
    for pos, cid in enumerate(order):
        end = starts[order[pos + 1]] if pos + 1 < len(order) else len(html)
        out[cid] = text_of(html[starts[cid] : end])
    return out


def remaining_after(page_text: str, transaction_id: str) -> str:
    """The "<amount> <CUR>" that follows the first "Remaining" label after `transaction_id`.

    Reads the remaining amount from the element that labels it, never "somewhere in the page":
    the same number also appears as the amount, refunded and charged-back figures.
    """
    start = page_text.index(transaction_id)
    m = re.search(r"Remaining\s+(\d+\.\d{2} [A-Z]{3})", page_text[start:])
    assert m, f"no Remaining amount after {transaction_id}: {page_text[start:][:300]}"
    return m.group(1)


def entries(html: str, complaint_id: str) -> list[str]:
    """Text of every row of a tab that links to `complaint_id` (a skipped duplicate has its own).

    A row runs from its complaint link to the next complaint link of the page.
    """
    marks = [(m.start(), m.group(1)) for m in re.finditer(r'href="/complaints/([^"/?#]+)"', html)]
    out = []
    for i, (pos, cid) in enumerate(marks):
        if cid == complaint_id:
            end = marks[i + 1][0] if i + 1 < len(marks) else len(html)
            out.append(text_of(html[pos:end]))
    return out
