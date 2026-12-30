# edu-billing — Architecture & Data Design

- **PostgreSQL tables:** `invoices`, `payments`, `aid_disbursements`, `refund_ledger` (`sql/schema.sql`).
- **Upstream callers:** `edu-campus` posts charges/refunds; `edu-documents` reads `GET /holds/{student_id}`.
- **Kafka contracts:**
  - Consumes `enrollment.created`, `enrollment.dropped` from `edu-campus`.
  - Publishes `financial.hold.changed` (`student_id`, `financial_hold`, `reason`) consumed by `edu-campus` and `edu-notifications`.
