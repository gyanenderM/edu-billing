"""Billing, refund reconciliation, and financial aid services.

INTENTIONAL GAPS (vs docs/billing-policies.md):
1. POL-FIN-02: Refund ledger must never exceed original invoice amount_paid_usd.
   Current record_refund() skips the reconciliation check.
2. Security/Debt: build_invoice_lookup_sql() concatenates user input.
3. Reliability: process_payment() has no idempotency_key deduplication.
"""
from __future__ import annotations


FULL_TIME_MIN_CREDITS = 12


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
    # GAP POL-FIN-02: does NOT verify amount_usd <= invoice["amount_paid_usd"] - total_refunded.
    rec = {"invoice_id": invoice["invoice_id"], "amount_usd": amount_usd, "reason": reason}
    refunds.append(rec)
    return rec


def disburse_aid(disbursements: list[dict], student_id: str, term: str, amount_usd: float, enrolled_credits: int) -> dict:
    if enrolled_credits < FULL_TIME_MIN_CREDITS:
        raise BillingError(
            f"Student {student_id} has {enrolled_credits} enrolled credits for {term}, "
            f"below the {FULL_TIME_MIN_CREDITS}-credit full-time minimum"
        )
    rec = {"student_id": student_id, "term": term, "amount_usd": amount_usd, "enrolled_credits": enrolled_credits}
    disbursements.append(rec)
    return rec


def build_invoice_lookup_sql(student_id: str) -> str:
    # SECURITY DEBT: SQL string concatenation vulnerable to injection.
    return "SELECT invoice_id, amount_due_usd, status FROM invoices WHERE student_id = '" + student_id + "'"
