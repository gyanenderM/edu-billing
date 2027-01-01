"""POST /aid/disbursements requires at least 12 enrolled credits (POL-AID-01)."""
from fastapi.testclient import TestClient

from app.main import DISBURSEMENTS, app

client = TestClient(app)


def _request(enrolled_credits):
    return {"student_id": "stu-101", "term": "2026-fall", "amount_usd": 1000.0,
            "enrolled_credits": enrolled_credits}


def _assert_rejected(enrolled_credits):
    before = list(DISBURSEMENTS)
    res = client.post("/aid/disbursements", json=_request(enrolled_credits))
    assert res.status_code == 400
    assert "below the 12-credit full-time minimum" in res.json()["detail"]
    assert "disbursement_id" not in res.json()
    assert DISBURSEMENTS == before


def _assert_accepted(enrolled_credits):
    before = list(DISBURSEMENTS)
    payload = _request(enrolled_credits)
    res = client.post("/aid/disbursements", json=payload)
    assert res.status_code == 200
    assert res.json() == payload
    assert DISBURSEMENTS == before + [payload]


def test_REQ_011_rejects_9_credits():
    _assert_rejected(9)


def test_REQ_011_rejects_0_credits():
    _assert_rejected(0)


def test_REQ_011_rejects_11_credits():
    _assert_rejected(11)


def test_REQ_012_rejection_leaves_rows_unchanged():
    _assert_accepted(12)  # start from a non-empty table
    _assert_rejected(5)


def test_REQ_012_retry_at_12_credits_appends_one_row():
    before = len(DISBURSEMENTS)
    _assert_rejected(5)
    _assert_accepted(12)
    assert len(DISBURSEMENTS) == before + 1


def test_REQ_013_accepts_12_credits():
    _assert_accepted(12)


def test_REQ_013_accepts_18_credits():
    _assert_accepted(18)
