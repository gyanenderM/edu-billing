# CampusFlow Billing & Financial Aid Policies

## POL-AID-01 — Full-Time Enrollment Minimum for Financial Aid
Financial aid disbursements via `/aid/disbursements` **must** require the student to be enrolled in at least **12 credits** for the term. Disbursements for fewer than 12 credits must be rejected.

## POL-FIN-02 — Refund Reconciliation Cap
Total refunds recorded against an invoice in `refund_ledger` **must never exceed** the `amount_paid_usd` collected on that invoice.

## POL-FIN-03 — Payment Idempotency
Every payment request to `POST /payments` **must** accept and enforce an `idempotency_key` so retries never double-charge a student.

## POL-FIN-04 — Financial Hold Broadcast
Whenever a student's balance status changes their hold state, `edu-billing` **must** publish a `financial.hold.changed` Kafka event so `edu-campus` and `edu-documents` stay synchronized.
