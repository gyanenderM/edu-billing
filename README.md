# CampusFlow Billing & Financial Aid Service (`edu-billing`)

Manages student invoices, payments, financial aid disbursements, tuition refund ledger, and financial holds.

## Integrations
- **Database:** PostgreSQL (`sql/schema.sql`)
- **Kafka Topics Consumed:** `enrollment.created`, `enrollment.dropped`
- **Kafka Topics Published:** `financial.hold.changed`
- **Called by:** `edu-campus` (charges/refunds), `edu-documents` (hold status check)

## Docs
- `docs/billing-policies.md` — Official finance & aid rules (diverges from current code)
- `docs/architecture-design.md` — Current DB schema, event contracts, and APIs
- `docs/new-features-requirements.md` — New PRD requiring DB schema migrations and event changes
