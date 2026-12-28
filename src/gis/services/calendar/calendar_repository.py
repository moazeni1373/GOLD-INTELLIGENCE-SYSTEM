from datetime import datetime, timezone

from sqlalchemy import text

from gis.db import engine


def load_calendar(calendar_code: str, at: datetime | None = None) -> dict | None:
    if at is None:
        at = datetime.now(timezone.utc)

    if at.tzinfo is None:
        raise ValueError("The reference datetime must be timezone-aware.")

    with engine.connect() as connection:
        calendar = connection.execute(
            text("""
                SELECT
                    c.calendar_id,
                    c.calendar_code,
                    c.calendar_name,
                    c.market_type,
                    c.is_active,
                    v.calendar_version_id,
                    v.version_number,
                    v.timezone_name,
                    v.effective_from,
                    v.effective_until
                FROM market.market_calendars c
                JOIN market.calendar_versions v
                  ON v.calendar_id = c.calendar_id
                WHERE c.calendar_code = :calendar_code
                  AND c.is_active = TRUE
                  AND v.version_status = 'APPROVED'
                  AND (v.effective_from IS NULL OR v.effective_from <= :at)
                  AND (v.effective_until IS NULL OR v.effective_until > :at)
                ORDER BY v.effective_from DESC NULLS LAST,
                         v.version_number DESC
                LIMIT 1
            """),
            {"calendar_code": calendar_code, "at": at},
        ).mappings().first()

        if calendar is None:
            return None

        version_id = calendar["calendar_version_id"]

        sessions = connection.execute(
            text("""
                SELECT weekday, session_name, open_time, close_time,
                       crosses_midnight, session_type
                FROM market.trading_sessions
                WHERE calendar_version_id = :version_id
                ORDER BY weekday, open_time
            """),
            {"version_id": version_id},
        ).mappings().all()

        holidays = connection.execute(
            text("""
                SELECT holiday_date, holiday_name, closure_type
                FROM market.market_holidays
                WHERE calendar_version_id = :version_id
            """),
            {"version_id": version_id},
        ).mappings().all()

        exceptions = connection.execute(
            text("""
                SELECT exception_date, exception_type, open_time,
                       close_time, crosses_midnight, exception_name
                FROM market.market_session_exceptions
                WHERE calendar_version_id = :version_id
            """),
            {"version_id": version_id},
        ).mappings().all()

    return {
        "calendar_code": calendar["calendar_code"],
        "calendar_name": calendar["calendar_name"],
        "market_type": calendar["market_type"],
        "version_number": calendar["version_number"],
        "timezone_name": calendar["timezone_name"],
        "sessions": [dict(row) for row in sessions],
        "holidays": [dict(row) for row in holidays],
        "exceptions": [dict(row) for row in exceptions],
    }
