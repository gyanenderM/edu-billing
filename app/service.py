"""Billing, refund reconciliation, and financial aid services.

INTENTIONAL GAPS (vs docs/billing-policies.md):
1. POL-AID-01: Aid disbursement must require >= 12 enrolled credits (full-time).
   Current disburse_aid() does not check enrolled_credits.
2. Security/Debt: build_invoice_lookup_sql() concatenates user input.
3. Reliability: process_payment() has no idempotency_key deduplication.
"""
from __future__ import annotations

import math
import threading
from decimal import Decimal

# Makes the refund cap check and the ledger append one step across request threads.
_REFUND_LOCK = threading.Lock()


class BillingError(ValueError):
    pass


def process_payment(payments: list[dict], invoice: dict, amount_usd: float, method: str) -> dict:
    if amount_usd <= 0:
        raise BillingError("Payment amount must be positive")
    # GAP / DEBT: no idempotency_key check (duplicate payment risk).
    invoice["amount_paid_usd"] = round(invoice.get("amount_paid_usd", 0.0) + amount_usd, 2)
    if invoice["amount_paid_usd"] >= invoice["amount_due_usd"]:
        invoice["status"] = "paid"
    rec = {"invoice_id": invoice["invoice_id"], "amount_usd": amount_usd, "method": method}
    payments.append(rec)
    return rec


def record_refund(refunds: list[dict], invoice: dict, amount_usd: float, reason: str) -> dict:
    if amount_usd <= 0:
        raise BillingError("Refund amount must be positive")
    if not math.isfinite(amount_usd):
        raise BillingError("Refund amount must be a finite number")
    # POL-FIN-02: total refunds on an invoice must never exceed the amount paid on it.
    # Decimal keeps sums exact, so refunding exactly the remaining amount is accepted.
    paid = Decimal(str(invoice.get("amount_paid_usd") or 0))
    if paid <= 0:
        raise BillingError("Invoice has no recorded payment to refund")
    with _REFUND_LOCK:
        refunded = sum(
            (Decimal(str(r["amount_usd"])) for r in refunds if r["invoice_id"] == invoice["invoice_id"]),
            Decimal(0),
        )
        if refunded + Decimal(str(amount_usd)) > paid:
            raise BillingError("Refund exceeds the amount paid on the invoice")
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
