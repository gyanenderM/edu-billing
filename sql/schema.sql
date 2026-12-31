-- CampusFlow Billing PostgreSQL Schema
CREATE TABLE IF NOT EXISTS invoices (
    invoice_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    course_code TEXT NOT NULL,
    amount_due_usd NUMERIC(10, 2) NOT NULL,
    amount_paid_usd NUMERIC(10, 2) NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(invoice_id),
    amount_usd NUMERIC(10, 2) NOT NULL,
    method TEXT NOT NULL,
    paid_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    idempotency_key TEXT CONSTRAINT payments_idempotency_key_key UNIQUE
);

-- Migration for existing databases (no-op once the column exists). The column is
-- nullable, so existing rows get NULL and the previous release keeps working.
ALTER TABLE payments
    ADD COLUMN IF NOT EXISTS idempotency_key TEXT CONSTRAINT payments_idempotency_key_key UNIQUE;

CREATE TABLE IF NOT EXISTS aid_disbursements (
    disbursement_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    term TEXT NOT NULL,
    amount_usd NUMERIC(10, 2) NOT NULL,
    disbursed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS refund_ledger (
    refund_id TEXT PRIMARY KEY,
    invoice_id TEXT NOT NULL REFERENCES invoices(invoice_id),
    amount_usd NUMERIC(10, 2) NOT NULL,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
