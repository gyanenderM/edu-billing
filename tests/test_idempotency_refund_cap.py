"""Acceptance tests for REQ-001 (payment idempotency) and REQ-002 (refund cap)."""
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import events, main
from app.service import BillingError, process_payment, record_refund

client = TestClient(main.app)


def _invoice(invoice_id="inv-t1", due=200.0, paid=0.0):
    return {"invoice_id": invoice_id, "student_id": "stu-t", "amount_due_usd": due,
            "amount_paid_usd": paid, "status": "open"}


@pytest.fixture(autouse=True)
def state():
    saved = dict(main.INVOICES), dict(main.HOLDS)
    main.INVOICES["inv-t1"] = _invoice(due=100.0)
    main.INVOICES["inv-t2"] = _invoice("inv-t2", due=100.0)
    for store in (main.PAYMENTS, main.REFUNDS, events.PUBLISHED_EVENTS):
        store.clear()
    yield
    for target, original in zip((main.INVOICES, main.HOLDS), saved):
        target.clear()
        target.update(original)


def _pay(key="k1", invoice_id="inv-t1", amount=100.0):
    return client.post("/payments", json={"invoice_id": invoice_id, "amount_usd": amount, "idempotency_key": key})


def _refund(amount, invoice_id="inv-t1"):
    return client.post("/ledger/refunds", json={"invoice_id": invoice_id, "amount_usd": amount})


def test_REQ_001_new_key_creates_one_payment():
    res = _pay()
    assert res.status_code == 200
    assert res.json()["payment_id"]
    assert main.PAYMENTS == [res.json()]
    assert res.json()["idempotency_key"] == "k1"


def test_REQ_001_retry_returns_original_without_side_effects():
    first, second = _pay(), _pay()
    assert second.status_code == 200
    assert second.json() == first.json()
    assert len(main.PAYMENTS) == 1
    assert main.INVOICES["inv-t1"]["amount_paid_usd"] == 100.0
    assert len(events.PUBLISHED_EVENTS) == 1


@pytest.mark.parametrize("change", [{"invoice_id": "inv-t2"}, {"amount": 50.0}])
def test_REQ_001_key_reuse_with_different_request_is_rejected(change):
    original = _pay().json()
    assert _pay(**change).status_code == 400
    assert main.PAYMENTS == [original]
    assert main.INVOICES["inv-t1"]["amount_paid_usd"] == 100.0
    assert main.INVOICES["inv-t2"]["amount_paid_usd"] == 0.0


def test_REQ_001_missing_key_is_validation_error():
    res = client.post("/payments", json={"invoice_id": "inv-t1", "amount_usd": 10.0})
    assert res.status_code == 422
    assert main.PAYMENTS == []


@pytest.mark.parametrize("key", ["", "   ", "k\n1"])
def test_REQ_001_invalid_key_is_rejected(key):
    assert _pay(key=key).status_code == 400
    assert main.PAYMENTS == []


def test_key_longer_than_64_is_rejected():
    res = _pay(key="k" * 65)
    assert res.status_code == 400
    assert "at most 64" in res.json()["detail"]
    assert main.PAYMENTS == []
    assert main.INVOICES["inv-t1"]["amount_paid_usd"] == 0.0


def test_REQ_001_key_of_64_characters_is_accepted():
    assert _pay(key="k" * 64).status_code == 200
    assert len(main.PAYMENTS) == 1


@pytest.mark.parametrize("amount", [0.0, -0.01])
def test_REQ_002_zero_refund_is_rejected(amount):
    refunds = []
    with pytest.raises(BillingError, match="Refund amount must be positive"):
        record_refund(refunds, _invoice(paid=100.0), amount, "drop")
    assert refunds == []


class _SlowList(list):
    """Widens the gap between check and append so an unlocked race shows up."""

    def __iter__(self):
        snapshot = list(super().__iter__())
        time.sleep(0.02)
        return iter(snapshot)


def _concurrently(fn, n=8):
    barrier = threading.Barrier(n)

    def run(_):
        barrier.wait()
        try:
            return fn()
        except BillingError:
            return None

    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(run, range(n)))


def test_REQ_001_concurrent_same_key_persists_one_payment():
    payments, inv = _SlowList(), _invoice()
    results = _concurrently(lambda: process_payment(payments, inv, 100.0, "card", "k1"))
    assert len(payments) == 1
    assert {rec["payment_id"] for rec, _ in results} == {payments[0]["payment_id"]}
    assert sum(created for _, created in results) == 1
    assert inv["amount_paid_usd"] == 100.0


def test_REQ_002_concurrent_refunds_cannot_exceed_cap():
    refunds, inv = _SlowList(), _invoice(paid=100.0)
    results = _concurrently(lambda: record_refund(refunds, inv, 60.0, "drop"))
    assert len(refunds) == 1
    assert sum(r is not None for r in results) == 1


def test_REQ_001_schema_declares_unique_idempotency_key():
    # Text check only: no Postgres server is available to execute the schema.
    schema = (Path(__file__).parents[1] / "sql" / "schema.sql").read_text()
    table = re.search(r"CREATE TABLE IF NOT EXISTS payments \((.*?)\n\);", schema, re.S).group(1)
    assert "idempotency_key TEXT NOT NULL" in table
    assert "UNIQUE (idempotency_key)" in table


@pytest.mark.parametrize("already, amount, accepted", [
    (40.0, 60.0, True),
    (40.0, 60.01, False),
    (100.0, 0.01, False),
    (100.0, 50.0, False),
    (40.0, 60.001, True),   # rounds to 60.00
    (40.0, 60.005, False),  # rounds to 60.01
    (40.0, 1e30, False),
])
def test_REQ_002_refund_cap(already, amount, accepted):
    main.INVOICES["inv-t1"]["amount_paid_usd"] = 100.0
    assert _refund(already).status_code == 200
    res = _refund(amount)
    assert res.status_code == (200 if accepted else 400)
    assert len(main.REFUNDS) == (2 if accepted else 1)
    assert sum(r["amount_usd"] for r in main.REFUNDS) == (100.0 if accepted else already)


def test_REQ_002_refund_cap_is_per_invoice():
    for invoice_id in ("inv-t1", "inv-t2"):
        main.INVOICES[invoice_id]["amount_paid_usd"] = 100.0
        assert _refund(100.0, invoice_id).status_code == 200


def test_REQ_002_repeated_cent_refunds_do_not_drift():
    refunds, inv = [], _invoice(paid=0.3)
    for _ in range(3):
        record_refund(refunds, inv, 0.1, "drop")
    with pytest.raises(BillingError):
        record_refund(refunds, inv, 0.01, "drop")


@pytest.mark.parametrize("amount", [0.001, float("nan"), float("inf")])
def test_unusable_amounts_are_rejected(amount):
    with pytest.raises(BillingError):
        record_refund([], _invoice(paid=100.0), amount, "drop")
    if amount != 0.001:
        with pytest.raises(BillingError):
            process_payment([], _invoice(), amount, "card", "k1")
