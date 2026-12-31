from app.service import disburse_aid, process_payment, record_refund


def test_payment_marks_invoice_paid():
    inv = {"invoice_id": "i1", "amount_due_usd": 100.0, "amount_paid_usd": 0.0, "status": "open"}
    payments = []
    process_payment(payments, inv, 100.0, "card", "k-baseline")
    assert inv["status"] == "paid"


def test_refund_and_aid_baseline():
    inv = {"invoice_id": "i1", "amount_paid_usd": 100.0}
    assert record_refund([], inv, 50.0, "drop")["amount_usd"] == 50.0
    assert disburse_aid([], "s1", "2026-fall", 1000.0, 9)["amount_usd"] == 1000.0
