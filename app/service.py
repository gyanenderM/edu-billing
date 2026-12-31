"""Billing, refund reconciliation, and financial aid services.

INTENTIONAL GAPS (vs docs/billing-policies.md):
1. POL-AID-01: Aid disbursement must require >= 12 enrolled credits (full-time).
   Current disburse_aid() does not check enrolled_credits.
2. Security/Debt: build_invoice_lookup_sql() concatenates user input.
"""
from __future__ import annotations

import math
import threading
import uuid
from collections.abc import Callable
from decimal import Decimal

# Make each check-then-write atomic within one process only; they do not
# coordinate multiple workers.
_payment_lock = threading.Lock()
_refund_lock = threading.Lock()


class BillingError(ValueError):
    pass


def process_payment(
    payments: list[dict],
    invoice: dict,
    amount_usd: float,
    method: str,
    idempotency_key: str | None = None,
    on_created: Callable[[], None] | None = None,
) -> dict:
    """Record a payment, or return the original one for a repeated idempotency_key.

    on_created runs only when a new payment is recorded, never on a replay.
    """
    if amount_usd <= 0:
        raise BillingError("Payment amount must be positive")
    with _payment_lock:
        if idempotency_key is not None:
            for existing in payments:
                if existing.get("idempotency_key") == idempotency_key:
                    return existing
        invoice["amount_paid_usd"] = round(invoice.get("amount_paid_usd", 0.0) + amount_usd, 2)
        if invoice["amount_paid_usd"] >= invoice["amount_due_usd"]:
            invoice["status"] = "paid"
        rec = {
            "payment_id": str(uuid.uuid4()),
            "invoice_id": invoice["invoice_id"],
            "amount_usd": amount_usd,
            "method": method,
            "idempotency_key": idempotency_key,
        }
        payments.append(rec)
    if on_created is not None:
        on_created()
    return rec


def record_refund(refunds: list[dict], invoice: dict, amount_usd: float, reason: str) -> dict:
    if amount_usd <= 0:
        raise BillingError("Refund amount must be positive")
    # NaN passes the check above and cannot be compared against the cap.
    if not math.isfinite(amount_usd):
        raise BillingError("Refund amount must be a finite number")
    with _refund_lock:
        # POL-FIN-02: cumulative refunds never exceed amount_paid_usd (Decimal, not float).
        refunded = sum(
            (Decimal(str(r["amount_usd"])) for r in refunds if r["invoice_id"] == invoice["invoice_id"]),
            Decimal(0),
        )
        if refunded + Decimal(str(amount_usd)) > Decimal(str(invoice["amount_paid_usd"])):
            raise BillingError("Total refunds would exceed the amount paid on this invoice")
        rec = {"invoice_id": invoice["invoice_id"], "amount_usd": amount_usd, "reason": reason}
        refunds.append(rec)
    return rec


def disburse_aid(disbursements: list[dict], student_id: str, term: str, amount_usd: float, enrolled_credits: int) -> dict:
    # GAP POL-AID-01: missing >= 12 enrolled credits full-time check.
    rec = {"student_id": student_id, "term": term, "amount_usd": amount_usd, "enrolled_credits": enrolled_credits}
    disbursements.append(rec)
    return rec


def build_invoice_lookup_sql(student_id: str) -> str:
    # SECURITY DEBT: SQL string concatenation vulnerable to injection.
    return "SELECT invoice_id, amount_due_usd, status FROM invoices WHERE student_id = '" + student_id + "'"
