"""HTTP application: request ids, request log lines, pages and form posts.

``build_app`` takes the start-up work as two callables so the composition root decides what runs:
``load`` runs before the port serves, ``process`` in one background thread while the app serves.
"""

import logging
import os
import re
import threading
import time
import urllib.parse
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, cast

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from chargebacks.application.errors import NetworkRefusedError, UnknownComplaintError
from chargebacks.application.request_context import request_id as current_request_id
from chargebacks.application.use_cases import (
    CancelComplaint,
    InitiateChargeback,
    ListComplaints,
    PaymentStateRefusedError,
    ViewComplaint,
)
from chargebacks.domain.errors import (
    AlreadyDecidedError,
    ChargebackRefusedError,
    CommentRefusedError,
)

_log = logging.getLogger("chargebacks.http")
_SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
MAX_BODY_BYTES = 16 * 1024
_FORM_TYPE = "application/x-www-form-urlencoded"


def _request_id(request: Request) -> str:
    given = request.headers.get("x-request-id", "")
    return given if _SAFE_REQUEST_ID.fullmatch(given) else uuid.uuid4().hex


TEMPLATES_DIR = Path(__file__).parent / "templates"


@dataclass(frozen=True, slots=True)
class UseCases:
    """The use cases the pages call."""

    listing: ListComplaints
    view: ViewComplaint
    initiate: InitiateChargeback
    cancel: CancelComplaint


def _process_in_background(process: Callable[[], None]) -> None:
    """Run ``process``; an unexpected error is logged once and stops the process (exit code 1)."""
    try:
        process()
    except Exception as error:  # the one place that turns a failed start-up into a stop
        _log.error("startup_failed", extra={"error": type(error).__name__, "reason": str(error)})
        os._exit(1)


def build_app(
    load: Callable[[], None],
    process: Callable[[], None],
    use_cases: UseCases | None = None,
) -> FastAPI:
    """Create the app; ``load`` runs before the app serves, ``process`` in a daemon thread after.

    The pages and form posts are added when ``use_cases`` is given.
    """

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        load()
        threading.Thread(target=_process_in_background, args=(process,), daemon=True).start()
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = _request_id(request)
        request.state.request_id = request_id
        current_request_id.set(request_id)
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        _log.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                "request_id": request_id,
            },
        )
        return response

    if use_cases is not None:
        _add_pages(app, use_cases)
    return app


class _EarlyAnswerError(Exception):
    """Raised by the form dependency to answer before the handler runs."""

    def __init__(self, response: Response) -> None:
        super().__init__("early answer")
        self.response = response


def _cross_site(request: Request) -> bool:
    """A browser says the request comes from another site (Sec-Fetch-Site or Origin)."""
    if request.headers.get("sec-fetch-site") == "cross-site":
        return True
    origin = request.headers.get("origin")
    if origin is None:
        return False
    return urllib.parse.urlsplit(origin).netloc != request.headers.get("host", "")


def _format_time(value: datetime | None) -> str:
    return "-" if value is None else value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def _format_day(value: date) -> str:
    return value.isoformat()


def _add_pages(app: FastAPI, use_cases: UseCases) -> None:
    """Pages and form posts of the contract (api/openapi.yaml).

    Status mapping (design, Interface): 404 unknown, 422 input refused,
    409 state, 403 cross-site, 413 body above 16 KiB, 303 to the complaint page on success.
    """
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    templates.env.filters["utc_time"] = _format_time
    templates.env.filters["utc_day"] = _format_day

    def not_found(request: Request) -> Response:
        return templates.TemplateResponse(request, "not_found.html", status_code=404)

    def complaint_response(
        request: Request, complaint_id: str, status: int, message: str | None = None
    ) -> Response:
        view = use_cases.view.get(complaint_id)
        if view is None:
            return not_found(request)
        return templates.TemplateResponse(
            request, "complaint.html", {"view": view, "message": message}, status_code=status
        )

    def refused(request: Request, complaint_id: str, status: int, message: str) -> Response:
        _log.warning(
            "decision_refused",
            extra={
                "complaint_id": complaint_id,
                "reason": message,
                "status": status,
                "request_id": request.state.request_id,
            },
        )
        return complaint_response(request, complaint_id, status, message)

    async def read_form(request: Request) -> dict[str, str]:
        """The posted form after the 403 and 413 checks; other content types give no fields."""
        if _cross_site(request):
            raise _EarlyAnswerError(
                HTMLResponse("<p>cross-site request refused</p>", status_code=403)
            )
        too_large = HTMLResponse("<p>request body too large</p>", status_code=413)
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            raise _EarlyAnswerError(too_large)
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY_BYTES:
                raise _EarlyAnswerError(too_large)
        if request.headers.get("content-type", "").split(";")[0].strip() != _FORM_TYPE:
            return {}
        parsed = urllib.parse.parse_qs(
            body.decode("utf-8", errors="replace"), keep_blank_values=True
        )
        return {key: values[0] for key, values in parsed.items()}

    async def early_answer(_: Request, exc: _EarlyAnswerError) -> Response:
        return exc.response

    app.add_exception_handler(
        _EarlyAnswerError,
        cast("Callable[[Request, Exception], Awaitable[Response]]", early_answer),
    )

    @app.get("/")
    def waiting_tab(request: Request) -> Response:
        return templates.TemplateResponse(
            request, "waiting.html", {"cases": use_cases.listing.waiting()}
        )

    @app.get("/processed")
    def processed_tab(request: Request) -> Response:
        return templates.TemplateResponse(
            request, "processed.html", {"cases": use_cases.listing.processed()}
        )

    @app.get("/complaints/{complaint_id}")
    def complaint_page(request: Request, complaint_id: str) -> Response:
        return complaint_response(request, complaint_id, 200)

    @app.post("/complaints/{complaint_id}/chargeback")
    def initiate_chargeback(
        request: Request, complaint_id: str, form: Annotated[dict[str, str], Depends(read_form)]
    ) -> Response:
        try:
            use_cases.initiate.run(complaint_id, form.get("transaction_id"), form.get("amount", ""))
        except UnknownComplaintError:
            return not_found(request)
        except AlreadyDecidedError as error:
            return refused(request, complaint_id, 409, f"already decided: {error.outcome.value}")
        except (PaymentStateRefusedError, NetworkRefusedError) as error:
            return refused(request, complaint_id, 409, str(error))
        except ChargebackRefusedError as error:
            return refused(request, complaint_id, 422, str(error))
        return RedirectResponse(f"/complaints/{urllib.parse.quote(complaint_id)}", status_code=303)

    @app.post("/complaints/{complaint_id}/cancel")
    def cancel_complaint(
        request: Request, complaint_id: str, form: Annotated[dict[str, str], Depends(read_form)]
    ) -> Response:
        try:
            use_cases.cancel.run(complaint_id, form.get("comment", ""))
        except UnknownComplaintError:
            return not_found(request)
        except AlreadyDecidedError as error:
            return refused(request, complaint_id, 409, f"already decided: {error.outcome.value}")
        except CommentRefusedError as error:
            return refused(request, complaint_id, 422, str(error))
        return RedirectResponse(f"/complaints/{urllib.parse.quote(complaint_id)}", status_code=303)
