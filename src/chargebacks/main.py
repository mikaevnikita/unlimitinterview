"""Composition root: wires the layers together and builds the ASGI app for uvicorn."""

import logging

from fastapi import FastAPI

from chargebacks.application.catalog import PaymentCatalog
from chargebacks.application.dto import LoadedFiles
from chargebacks.application.errors import InvalidInputError
from chargebacks.application.use_cases import (
    CancelComplaint,
    InitiateChargeback,
    ListComplaints,
    StartUp,
    ViewComplaint,
)
from chargebacks.infrastructure.clock import SystemClock
from chargebacks.infrastructure.logging import configure_logging
from chargebacks.infrastructure.memory_store import InMemoryCaseStore
from chargebacks.infrastructure.network import SimulatedNetwork
from chargebacks.infrastructure.settings import Settings, SettingsError
from chargebacks.infrastructure.xlsx_source import XlsxSource
from chargebacks.interface.app import UseCases, build_app

PAYMENT_COLUMNS = (
    "transaction_id",
    "merchant_order_id",
    "acquirer_reference",
    "transaction_time_utc",
    "merchant_name",
    "card_token",
    "card_scheme",
    "cardholder_name",
    "cardholder_email",
    "cardholder_phone",
    "amount",
    "currency",
    "status",
    "refunded_amount",
    "charged_back_amount",
)
"""The headers of the payments file."""

COMPLAINT_COLUMNS = (
    "complaint_id",
    "received_time_utc",
    "transaction_id",
    "acquirer_reference",
    "purchase_date_utc",
    "merchant_name",
    "card_token",
    "disputed_amount",
    "currency",
    "reason",
    "notes",
)
"""The headers of the complaints file."""

_log = logging.getLogger("chargebacks.app")


def create_app() -> FastAPI:
    """Build the service (``uvicorn chargebacks.main:create_app --factory``)."""
    configure_logging()
    try:
        settings = Settings.from_env()
    except SettingsError as error:
        _log.error("settings_refused", extra={"reason": str(error)})
        raise SystemExit(1) from None
    store = InMemoryCaseStore()
    clock = SystemClock()
    catalog = PaymentCatalog()
    network = SimulatedNetwork(settings.network_refusal_percent, settings.network_seed)
    start_up = StartUp(
        XlsxSource(settings.payments_file, PAYMENT_COLUMNS, "payments"),
        XlsxSource(settings.complaints_file, COMPLAINT_COLUMNS, "complaints"),
        store,
        network,
        clock,
        catalog,
    )
    files = {"payments": settings.payments_file, "complaints": settings.complaints_file}

    loaded: list[LoadedFiles] = []

    def load() -> None:
        try:
            loaded.append(start_up.load())
        except InvalidInputError as error:
            for problem in error.problems:
                fields = {
                    "file": files[problem.file],
                    "row": problem.row,
                    "column": problem.column,
                    "detail": problem.message,
                }
                _log.error(
                    "input_problem", extra={k: v for k, v in fields.items() if v is not None}
                )
            _log.error("startup_refused", extra={"problems": len(error.problems)})
            raise

    def process() -> None:
        report = start_up.process(loaded[0])
        _log.info(
            "startup_done",
            extra={
                "auto": report.auto,
                "waiting": report.waiting,
                "withdrawn": report.withdrawn,
                "duplicates": report.duplicates,
                "refusal_percent": settings.network_refusal_percent,
                "seed": settings.network_seed,
            },
        )

    use_cases = UseCases(
        listing=ListComplaints(store),
        view=ViewComplaint(store, catalog),
        initiate=InitiateChargeback(store, network, clock, catalog),
        cancel=CancelComplaint(store, clock),
    )
    return build_app(load=load, process=process, use_cases=use_cases)
