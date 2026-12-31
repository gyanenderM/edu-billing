"""REQ-008 (schema), REQ-009 (idempotent payments), REQ-010 (refund cap)."""
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import events, main
from app.service import BillingError, process_payment, record_refund

SCHEMA = (Path(__file__).parents[1] / "sql" / "schema.sql").read_text()
client = TestClient(main.app)


def invoice(invoice_id, due=100.0, paid=0.0):
    return {"invoice_id": invoice_id, "student_id": f"stu-{invoice_id}", "course_code": "CS1",
            "amount_due_usd": due, "amount_paid_usd": paid, "status": "open"}


@pytest.fixture(autouse=True)
def state(monkeypatch):
    monkeypatch.setattr(main, "INVOICES", {"I-1": invoice("I-1"), "I-2": invoice("I-2", due=250.0)})
    monkeypatch.setattr(main, "PAYMENTS", [])
    monkeypatch.setattr(main, "REFUNDS", [])
    monkeypatch.setattr(main, "HOLDS", {"stu-I-1": True})
    monkeypatch.setattr(events, "PUBLISHED_EVENTS", [])


def pay(invoice_id="I-1", amount=100.0, **extra):
    return client.post("/payments", json={"invoice_id": invoice_id, "amount_usd": amount, **extra})


def refund(amount, invoice_id="I-1"):
    return client.post("/ledger/refunds", json={"invoice_id": invoice_id, "amount_usd": amount})


def refunded():
    return round(sum(r["amount_usd"] for r in main.REFUNDS), 2)


# REQ-008. No PostgreSQL server is available to these tests: the DDL text is
# checked, and UNIQUE/NULL behaviour is exercised on SQLite.

def payments_ddl():
    return re.search(r"CREATE TABLE IF NOT EXISTS payments \(.*?\n\);", SCHEMA, re.S).group(0)


def test_schema_declares_nullable_unique_text_column():
    column = "idempotency_key TEXT CONSTRAINT payments_idempotency_key_key UNIQUE"
    assert column in payments_ddl()
    assert f"ADD COLUMN IF NOT EXISTS {column};" in SCHEMA


def test_unique_column_rejects_duplicates_but_allows_nulls():
    db = sqlite3.connect(":memory:")
    db.execute(payments_ddl().replace("DEFAULT NOW()", "DEFAULT CURRENT_TIMESTAMP"))
    insert = ("INSERT INTO payments (payment_id, invoice_id, amount_usd, method, idempotency_key) "
              "VALUES (?, 'I-1', 1, 'card', ?)")
    db.execute(insert, ("p1", "k-1"))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(insert, ("p2", "k-1"))
    db.execute(insert, ("p3", None))
    db.execute(insert, ("p4", None))


# REQ-009

def test_new_key_creates_one_payment():
    res = pay(idempotency_key="abc")
    assert res.status_code == 200
    assert len(main.PAYMENTS) == 1
    assert main.PAYMENTS[0]["idempotency_key"] == "abc"
    assert res.json()["payment_id"] == main.PAYMENTS[0]["payment_id"]


def test_repeat_returns_original_without_side_effects():
    first = pay(idempotency_key="abc")
    second = pay(idempotency_key="abc")
    assert second.status_code == 200
    assert second.json() == first.json()
    assert len(main.PAYMENTS) == 1
    assert main.INVOICES["I-1"]["amount_paid_usd"] == 100.0
    assert len(events.PUBLISHED_EVENTS) == 1


def test_repeat_with_different_body_returns_original():
    first = pay(idempotency_key="abc")
    second = pay("I-2", 250.0, idempotency_key="abc")
    assert second.json() == first.json()
    assert len(main.PAYMENTS) == 1
    assert main.INVOICES["I-2"]["amount_paid_usd"] == 0.0
    assert main.INVOICES["I-2"]["status"] == "open"


class SlowList(list):
    """Widens the check-then-append window so an unlocked race would show."""

    def __iter__(self):
        snapshot = list(super().__iter__())
        time.sleep(0.05)
        return iter(snapshot)


def test_concurrent_requests_with_same_key(monkeypatch):
    monkeypatch.setattr(main, "PAYMENTS", SlowList())
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: pay(idempotency_key="abc"), range(2)))
    assert [r.status_code for r in results] == [200, 200]
    assert results[0].json() == results[1].json()
    assert len(main.PAYMENTS) == 1
    assert len(events.PUBLISHED_EVENTS) == 1


def test_without_key_behaves_as_before():
    assert pay(amount=10.0).status_code == 200
    assert pay(amount=10.0).status_code == 200
    assert [p["idempotency_key"] for p in main.PAYMENTS] == [None, None]
    assert main.INVOICES["I-1"]["amount_paid_usd"] == 20.0


def test_positivity_and_unknown_invoice_checks_still_apply_with_known_key():
    pay(idempotency_key="abc")
    assert pay(amount=0, idempotency_key="abc").status_code == 400
    assert pay("nope", idempotency_key="abc").status_code == 404
    with pytest.raises(BillingError):
        process_payment(main.PAYMENTS, main.INVOICES["I-1"], -1, "card", "abc")


# REQ-010

@pytest.mark.parametrize("paid, prior, amount, status, total", [
    (100.0, [], 100.0, 200, 100.0),
    (100.0, [60.0], 40.0, 200, 100.0),
    (100.0, [60.0], 40.01, 400, 60.0),
    (100.0, [100.0], 0.01, 400, 100.0),
    (0.0, [], 0.01, 400, 0.0),
    (100.0, [], 0.0, 400, 0.0),
    (100.0, [], -5.0, 400, 0.0),
    (0.3, [0.1], 0.2, 200, 0.3),  # exact cap despite float rounding
    (500.0, [400.0], 200.0, 400, 400.0),  # PRD AC-2.2
])
def test_refund_cap(paid, prior, amount, status, total):
    main.INVOICES["I-1"]["amount_paid_usd"] = paid
    for p in prior:
        assert refund(p).status_code == 200
    assert refund(amount).status_code == status
    assert refunded() == total


def test_cap_is_per_invoice():
    main.INVOICES["I-1"]["amount_paid_usd"] = 100.0
    main.INVOICES["I-2"]["amount_paid_usd"] = 100.0
    assert refund(100.0).status_code == 200
    assert refund(100.0, "I-2").status_code == 200


@pytest.mark.parametrize("amount", [float("nan"), float("inf")])
def test_non_finite_refund_rejected(amount):
    with pytest.raises(BillingError):
        record_refund([], invoice("I-1", paid=100.0), amount, "drop")


def test_concurrent_refunds_never_exceed_cap(monkeypatch):
    main.INVOICES["I-1"]["amount_paid_usd"] = 100.0
    monkeypatch.setattr(main, "REFUNDS", SlowList())
    main.REFUNDS.append({"invoice_id": "I-1", "amount_usd": 60.0, "reason": "drop"})
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: refund(30.0), range(2)))
    assert sorted(r.status_code for r in results) == [200, 400]
    assert refunded() == 90.0
