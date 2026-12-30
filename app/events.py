"""Kafka event consumer/producer stubs for edu-billing."""
from __future__ import annotations

KAFKA_TOPICS_CONSUMED = ["enrollment.created", "enrollment.dropped"]
KAFKA_TOPIC_HOLD_CHANGED = "financial.hold.changed"

PUBLISHED_EVENTS: list[dict] = []


def publish_hold_changed(student_id: str, hold_active: bool, reason: str) -> dict:
    event = {
        "topic": KAFKA_TOPIC_HOLD_CHANGED,
        "student_id": student_id,
        "financial_hold": hold_active,
        "reason": reason,
    }
    PUBLISHED_EVENTS.append(event)
    return event
