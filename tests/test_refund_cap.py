import pytest
from fastapi.testclient import TestClient

from app import main
from app.service import BillingError, record_refund

client = TestClient(main.app)


def invoice(invoice_id, **fields):
    return {"invoice_id": invoice_id, "student_id": "stu-test", "amount_due_usd": 100.0, "status": "paid", **fields}


@pytest.fixture(autouse=True)
def ledger(monkeypatch):
    """Give each test its own invoices and an empty refund ledger."""
    refunds = []
    invoices = {i: invoice(i, amount_paid_usd=100.0) for i in ("inv-a", "inv-b")}
    monkeypatch.setattr(main, "REFUNDS", refunds)
    monkeypatch.setattr(main, "INVOICES", invoices)
    return refunds


def post_refund(invoice_id, amount):
    return client.post("/ledger/refunds", json={"invoice_id": invoice_id, "amount_usd": amount})


def entry(invoice_id, amount):
    return {"invoice_id": invoice_id, "amount_usd": amount, "reason": "course_drop"}


def test_REQ_008_full_refund_of_amount_paid_is_accepted(ledger):
    response = post_refund("inv-a", 100.0)

    assert response.status_code == 200
    assert ledger == [entry("inv-a", 100.0)]


def test_REQ_008_refund_over_remaining_amount_is_rejected(ledger):
    assert post_refund("inv-a", 60.0).status_code == 200

    response = post_refund("inv-a", 50.0)

    assert response.status_code == 400
    assert "exceeds the amount paid" in response.json()["detail"]
    assert ledger == [entry("inv-a", 60.0)]


def test_REQ_008_refund_of_exact_remaining_amount_is_accepted(ledger):
    assert post_refund("inv-a", 60.0).status_code == 200

    assert post_refund("inv-a", 40.0).status_code == 200
    assert sum(r["amount_usd"] for r in ledger) == 100.0


def test_REQ_008_cents_adding_up_to_amount_paid_are_accepted(ledger):
    main.INVOICES["inv-a"]["amount_paid_usd"] = 0.3

    assert post_refund("inv-a", 0.1).status_code == 200
    assert post_refund("inv-a", 0.2).status_code == 200
    assert post_refund("inv-a", 0.01).status_code == 400
    assert len(ledger) == 2


def test_REQ_008_cap_ignores_refunds_on_other_invoices(ledger):
    assert post_refund("inv-b", 100.0).status_code == 200

    assert post_refund("inv-a", 100.0).status_code == 200
    assert ledger == [entry("inv-b", 100.0), entry("inv-a", 100.0)]


@pytest.mark.parametrize("paid_fields", [{"amount_paid_usd": 0.0}, {"amount_paid_usd": None}, {}])
def test_REQ_009_refund_without_recorded_payment_is_rejected(ledger, paid_fields):
    main.INVOICES["inv-unpaid"] = invoice("inv-unpaid", **paid_fields)

    response = post_refund("inv-unpaid", 10.0)

    assert response.status_code == 400
    assert response.json()["detail"] == "Invoice has no recorded payment to refund"
    assert ledger == []


def test_REQ_009_REQ_010_unknown_invoice_returns_400(ledger):
    response = post_refund("inv-missing", 10.0)

    assert response.status_code == 400
    assert response.json() == {"detail": "Invoice not found"}
    assert ledger == []


def test_REQ_010_service_over_refund_raises_and_does_not_append():
    refunds = [entry("inv-a", 60.0)]

    with pytest.raises(BillingError, match="exceeds the amount paid"):
        record_refund(refunds, invoice("inv-a", amount_paid_usd=100.0), 40.01, "course_drop")

    assert refunds == [entry("inv-a", 60.0)]


@pytest.mark.parametrize("amount", [0.0, -1.0])
def test_REQ_010_non_positive_refund_is_rejected(amount):
    refunds = []

    with pytest.raises(BillingError, match="must be positive"):
        record_refund(refunds, invoice("inv-a", amount_paid_usd=100.0), amount, "course_drop")

    assert refunds == []


@pytest.mark.parametrize("amount", [float("nan"), float("inf")])
def test_REQ_010_non_finite_refund_is_rejected(amount):
    refunds = []

    with pytest.raises(BillingError, match="finite"):
        record_refund(refunds, invoice("inv-a", amount_paid_usd=100.0), amount, "course_drop")

    assert refunds == []
