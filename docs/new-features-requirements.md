# edu-billing — New Features & Schema Evolution PRD

## Feature 1: Scholarship Awards & Credit Allocation *(Must-Have)*
Add a `scholarship_awards` table (`award_id`, `student_id`, `term`, `name`, `amount_usd`, `status`) and apply approved awards automatically to open invoices via an `invoice_adjustments` ledger table.

### Acceptance Criteria
- **AC-1.1:** Given an approved scholarship of \$500 on an open \$1,200 invoice, then an `invoice_adjustments` row is created and `amount_due_usd` drops to \$700.
- **AC-1.2:** Given a scholarship exceeds remaining balance, then excess credit is retained without creating a negative invoice balance.

## Feature 2: Idempotent Payments & Refund Cap Enforcement *(Must-Have)*
Add an `idempotency_key TEXT UNIQUE` column to `payments` and enforce `sum(refunds) <= amount_paid_usd` in `record_refund()`.

### Acceptance Criteria
- **AC-2.1:** Given two `POST /payments` calls share the same `idempotency_key`, then the second returns the original payment without adding a second row.
- **AC-2.2:** Given an invoice has \$500 paid and \$400 refunded, when a \$200 refund is requested, then return `400`.

## Feature 3: Financial Aid Full-Time Eligibility Gate *(Must-Have)*
Block `POST /aid/disbursements` when `enrolled_credits < 12` unless a `part_time_exception` approval ID is provided.
