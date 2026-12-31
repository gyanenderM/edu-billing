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
    idempotency_key TEXT NOT NULL,
    CONSTRAINT payments_idempotency_key_key UNIQUE (idempotency_key)
);

-- Upgrade a payments table created before idempotency_key existed (safe to re-run).
-- Rollback: ALTER TABLE payments DROP CONSTRAINT payments_idempotency_key_key;
--           ALTER TABLE payments DROP COLUMN idempotency_key;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
UPDATE payments SET idempotency_key = 'legacy-' || payment_id WHERE idempotency_key IS NULL;
ALTER TABLE payments ALTER COLUMN idempotency_key SET NOT NULL;
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'payments_idempotency_key_key' AND conrelid = 'payments'::regclass
    ) THEN
        ALTER TABLE payments ADD CONSTRAINT payments_idempotency_key_key UNIQUE (idempotency_key);
    END IF;
END $$;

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
