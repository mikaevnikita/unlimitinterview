"""Wait reasons and outcomes of a complaint; the enum values are the texts shown on screen."""

from enum import StrEnum


class WaitReason(StrEnum):
    """Why a complaint waits for an operator. The value is the text the operator reads."""

    TRANSACTION_ID_NOT_FOUND = "transaction ID not found"
    ARN_NOT_FOUND = "ARN not found"
    ID_ARN_CONFLICT = "transaction ID and ARN point to different payments"
    PAYMENT_NOT_FOUND = "payment not found"
    SEVERAL_CANDIDATES = "several candidate payments"
    REASON_NEEDS_REVIEW = "reason needs review"
    CARD_DIFFERS = "card differs"
    MERCHANT_DIFFERS = "merchant differs"
    CURRENCY_DIFFERS = "currency differs"
    AMOUNT_DIFFERS = "amount differs"
    DATE_DIFFERS = "date differs"
    PAYMENT_PENDING = "payment is pending"
    PAYMENT_DECLINED = "payment was declined"
    PAYMENT_REFUNDED = "payment was refunded"
    PAYMENT_PARTLY_REFUNDED = "payment partly refunded"
    PAYMENT_CHARGED_BACK = "payment already charged back"
    SEVERAL_COMPLAINTS = "several complaints for one payment"
    NETWORK_REFUSED = "network refused the chargeback"


class Outcome(StrEnum):
    """Where a complaint stands. Only ``WAITING`` can change (INV-2)."""

    WAITING = "waiting for review"
    AUTO_CHARGEBACK = "chargeback initiated automatically"
    MANUAL_CHARGEBACK = "chargeback initiated manually"
    CANCELLED = "cancelled"
    CLOSED_WITHDRAWN = "closed: withdrawn"
    DUPLICATE_ROW = "duplicate row skipped"
