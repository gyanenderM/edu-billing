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
from decimal import ROUND_HALF_UP, Decimal

MAX_IDEMPOTENCY_KEY_LENGTH = 64
_CENT = Decimal("0.01")

# Sync FastAPI handlers run in a threadpool, so each check-then-write on the in-memory
# stores must be atomic. These locks only cover a single process.
_payment_lock = threading.Lock()
_refund_lock = threading.Lock()


class BillingError(ValueError):
    pass


def process_payment(
    payments: list[dict], invoice: dict, amount_usd: float, method: str, idempotency_key: str
) -> tuple[dict, bool]:
    """Return (payment record, created). created is False when a retry replays a payment."""
    if not idempotency_key or not idempotency_key.strip():
        raise BillingError("idempotency_key is required")
    if len(idempotency_key) > MAX_IDEMPOTENCY_KEY_LENGTH or not idempotency_key.isprintable():
        raise BillingError(f"idempotency_key must be at most {MAX_IDEMPOTENCY_KEY_LENGTH} printable characters")
    if not math.isfinite(amount_usd):
        raise BillingError("Payment amount must be a finite number")

    with _payment_lock:
        existing = next((p for p in payments if p.get("idempotency_key") == idempotency_key), None)
        if existing:
            if (existing["invoice_id"] != invoice["invoice_id"]
                    or Decimal(str(existing["amount_usd"])) != Decimal(str(amount_usd))):
                raise BillingError("idempotency_key already used with a different invoice or amount")
            return existing, False

        if amount_usd <= 0:
            raise BillingError("Payment amount must be positive")
        invoice["amount_paid_usd"] = round(invoice.get("amount_paid_usd", 0.0) + amount_usd, 2)
        if invoice["amount_paid_usd"] >= invoice["amount_due_usd"]:
            invoice["status"] = "paid"
        rec = {
            "payment_id": f"pay-{uuid.uuid4().hex}",
            "idempotency_key": idempotency_key,
            "invoice_id": invoice["invoice_id"],
            "amount_usd": amount_usd,
            "method": method,
        }
        payments.append(rec)
        return rec, True


def record_refund(refunds: list[dict], invoice: dict, amount_usd: float, reason: str) -> dict:
    """Record a refund, rejecting non-positive amounts and totals above the amount paid. QACHECK"""
    if amount_usd <= 0:
        raise BillingError("Refund amount must be positive")
    if not math.isfinite(amount_usd):
        raise BillingError("Refund amount must be a finite number")

    # In Postgres, this check and the insert must share one transaction that first locks
    # the invoice row (SELECT ... FOR UPDATE).
    with _refund_lock:
        already_refunded = sum(
            (Decimal(str(r["amount_usd"])) for r in refunds if r.get("invoice_id") == invoice["invoice_id"]),
            Decimal("0"),
        )
        remaining = Decimal(str(invoice.get("amount_paid_usd", 0))) - already_refunded
        # Compare before rounding too: quantize() raises on very large values.
        requested = Decimal(str(amount_usd))
        if requested < remaining + _CENT:
            requested = requested.quantize(_CENT, rounding=ROUND_HALF_UP)
        if requested > remaining:
            raise BillingError("Refund would exceed amount paid on invoice")
        if requested <= 0:
            raise BillingError("Refund amount must be positive")
        rec = {"invoice_id": invoice["invoice_id"], "amount_usd": float(requested), "reason": reason}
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
