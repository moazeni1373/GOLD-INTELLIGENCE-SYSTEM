from datetime import datetime, timezone

from gis.services.calendar import calendar_gate


def approved_always_policy():
    return {
        "policy_version": 1,
        "schedule_mode": "ALWAYS",
        "request_timeout_seconds": 20,
        "policy_status": "APPROVED",
        "effective_from": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "effective_until": None,
    }


def test_always_policy_allows_when_market_closed(monkeypatch):
    monkeypatch.setattr(
        calendar_gate,
        "resolve_from_calendar_data",
        lambda *args: {
            "status": "CLOSED",
            "reason": "WEEKEND",
        },
    )

    result = calendar_gate.evaluate_gate(
        source_active=True,
        policy=approved_always_policy(),
        calendar=None,
        calendar_code="XAUUSD_SPOT",
        at=datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc),
    )

    assert result["decision"] == "ALLOW"
    assert result["provider_decision"] == "ALLOW"
    assert result["market_status"] == "CLOSED"
    assert result["request_timeout_seconds"] == 20


def test_always_policy_allows_when_market_unknown(monkeypatch):
    monkeypatch.setattr(
        calendar_gate,
        "resolve_from_calendar_data",
        lambda *args: {
            "status": "UNKNOWN",
            "reason": "CALENDAR_NOT_APPROVED",
        },
    )

    result = calendar_gate.evaluate_gate(
        source_active=True,
        policy=approved_always_policy(),
        calendar=None,
        calendar_code="XAUUSD_SPOT",
        at=datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc),
    )

    assert result["decision"] == "ALLOW"
    assert result["provider_decision"] == "ALLOW"
    assert result["market_status"] == "UNKNOWN"
    assert result["request_timeout_seconds"] == 20
