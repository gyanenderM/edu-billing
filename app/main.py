"""CampusFlow Billing FastAPI entrypoint."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .events import KAFKA_TOPICS_CONSUMED, publish_hold_changed
from .service import BillingError, build_invoice_lookup_sql, disburse_aid, process_payment, record_refund

app = FastAPI(title="CampusFlow Billing API", version="1.0.0")

INVOICES: dict[str, dict] = {
    "inv-1001": {"invoice_id": "inv-1001", "student_id": "stu-101", "course_code": "CS101", "amount_due_usd": 1200.0, "amount_paid_usd": 1200.0, "status": "paid"},
    "inv-1002": {"invoice_id": "inv-1002", "student_id": "stu-102", "course_code": "CS201", "amount_due_usd": 1500.0, "amount_paid_usd": 0.0, "status": "open"},
}
PAYMENTS: list[dict] = []
REFUNDS: list[dict] = []
DISBURSEMENTS: list[dict] = []
HOLDS: dict[str, bool] = {"stu-102": True}


class ChargeIn(BaseModel):
    student_id: str
    course_code: str
    amount_usd: float


class PaymentIn(BaseModel):
    invoice_id: str
    amount_usd: float
    method: str = "card"
    idempotency_key: str | None = None


class RefundIn(BaseModel):
    invoice_id: str
    amount_usd: float
    reason: str = "course_drop"


class AidIn(BaseModel):
    student_id: str
    term: str
    amount_usd: float
    enrolled_credits: int


@app.get("/health")
def health():
    return {"ok": True, "service": "edu-billing", "consumes": KAFKA_TOPICS_CONSUMED}


@app.get("/holds/{student_id}")
def get_hold(student_id: str):
    return {"student_id": student_id, "financial_hold": HOLDS.get(student_id, False)}


@app.post("/ledger/charges")
def create_charge(body: ChargeIn):
    inv_id = f"inv-{len(INVOICES) + 1001}"
    inv = {"invoice_id": inv_id, "student_id": body.student_id, "course_code": body.course_code,
           "amount_due_usd": body.amount_usd, "amount_paid_usd": 0.0, "status": "open"}
    INVOICES[inv_id] = inv
    HOLDS[body.student_id] = True
    publish_hold_changed(body.student_id, True, f"Unpaid invoice {inv_id}")
    return inv


@app.post("/payments")
def pay_invoice(body: PaymentIn):
    inv = INVOICES.get(body.invoice_id)
    if not inv:
        raise HTTPException(404, "Invoice not found")

    def clear_hold_if_paid() -> None:
        if inv["status"] == "paid":
            HOLDS[inv["student_id"]] = False
            publish_hold_changed(inv["student_id"], False, f"Paid invoice {inv['invoice_id']}")

    try:
        return process_payment(
            PAYMENTS, inv, body.amount_usd, body.method,
            idempotency_key=body.idempotency_key, on_created=clear_hold_if_paid,
        )
    except BillingError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/ledger/refunds")
def refund(body: RefundIn):
    inv = INVOICES.get(body.invoice_id)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    try:
        return record_refund(REFUNDS, inv, body.amount_usd, body.reason)
    except BillingError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/aid/disbursements")
def aid(body: AidIn):
    return disburse_aid(DISBURSEMENTS, body.student_id, body.term, body.amount_usd, body.enrolled_credits)


@app.get("/invoices/search")
def search_invoices(student_id: str):
    return {"query_preview": build_invoice_lookup_sql(student_id), "results": []}
