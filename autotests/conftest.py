"""Fixtures: the service image started with `docker run`, files written with openpyxl.

`task_service` — one container per test module on the task's two files, refusal share 0 %
(read-only tests only). `fresh_task_service` — the same, new for one test that changes state.
`start` — a factory for any other container; every container it starts is removed when the
test ends. Containers carry a label, so a final sweep removes leftovers even after a crash.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import harness
import pytest
from harness import Service


@pytest.fixture(scope="session", autouse=True)
def _docker_ready() -> Iterator[None]:
    if not harness.image_exists():
        pytest.exit(f"image {harness.IMAGE} not found: run `make build` first", returncode=2)
    harness.remove_labelled_containers()
    yield
    harness.remove_labelled_containers()


@pytest.fixture(scope="module")
def task_service() -> Iterator[Service]:
    svc = harness.start_service()
    try:
        yield svc
    finally:
        svc.remove()


@pytest.fixture
def fresh_task_service() -> Iterator[Service]:
    svc = harness.start_service()
    try:
        yield svc
    finally:
        svc.remove()


@pytest.fixture
def start() -> Iterator[Callable[..., Service]]:
    started: list[Service] = []

    def _start(*args: object, **kwargs: object) -> Service:
        svc = harness.start_service(*args, **kwargs)
        started.append(svc)
        return svc

    yield _start
    for svc in started:
        svc.remove()


@pytest.fixture
def files(tmp_path: Path) -> Callable[..., tuple[Path, Path]]:
    """Write a payments file and a complaints file into the test's own directory."""

    def _files(payments: list[dict], complaints: list[dict], **kw: object) -> tuple[Path, Path]:
        p = harness.write_xlsx(tmp_path / "payments.xlsx", harness.PAYMENT_COLUMNS, payments)
        c = harness.write_xlsx(
            tmp_path / "complaints.xlsx", harness.COMPLAINT_COLUMNS, complaints, **kw
        )
        return p, c

    return _files


@pytest.fixture(scope="session")
def large_files(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """10 000 payments and 1 000 complaints (every 10th one waits), written once."""
    d = tmp_path_factory.mktemp("large")
    harness.write_large(d / "payments.xlsx", d / "complaints.xlsx")
    return d / "payments.xlsx", d / "complaints.xlsx"


@pytest.fixture(scope="session")
def large_service(
    large_files: tuple[Path, Path],
) -> Iterator[Service]:
    """The large files, refusal share 0 %, started and fully processed (`startup_done` seen)."""
    svc = harness.start_service(*large_files)
    try:
        yield svc
    finally:
        svc.remove()
