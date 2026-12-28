from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from gis.services.calendar.calendar_repository import load_calendar


VALID_CLOSURE_TYPES = {"FULL_DAY", "PARTIAL_DAY"}
VALID_EXCEPTION_TYPES = {
    "FULL_CLOSURE",
    "LATE_OPEN",
    "EARLY_CLOSE",
    "CUSTOM_SESSION",
}


def _result(
    status: str,
    calendar_code: str,
    local_time=None,
    version=None,
    reason=None,
) -> dict:
    return {
        "calendar_code": calendar_code,
        "status": status,
        "local_time": local_time.isoformat() if local_time else None,
        "calendar_version": version,
        "reason": reason,
    }


def _interval(
    start_date: date,
    open_time: time,
    close_time: time,
    crosses_midnight: bool,
    tz: ZoneInfo,
):
    if open_time is None or close_time is None:
        return None

    if crosses_midnight and close_time >= open_time:
        return None

    if not crosses_midnight and close_time <= open_time:
        return None

    start = datetime.combine(start_date, open_time, tzinfo=tz)

    end_date = (
        start_date + timedelta(days=1)
        if crosses_midnight
        else start_date
    )

    end = datetime.combine(end_date, close_time, tzinfo=tz)

    if end <= start:
        return None

    return start, end


def _exception_map(exceptions: list) -> dict:
    result = {}

    for exception in exceptions:
        exception_date = exception["exception_date"]
        exception_type = str(exception["exception_type"]).upper()

        if exception_date in result:
            raise ValueError(
                f"Multiple session exceptions exist for {exception_date}."
            )

        if exception_type not in VALID_EXCEPTION_TYPES:
            raise ValueError(
                f"Unsupported exception type: {exception_type}."
            )

        result[exception_date] = exception

    return result


def _holiday_map(holidays: list) -> dict:
    result = {}

    for holiday in holidays:
        holiday_date = holiday["holiday_date"]
        closure_type = str(holiday["closure_type"]).upper()

        if holiday_date in result:
            raise ValueError(
                f"Multiple holiday records exist for {holiday_date}."
            )

        if closure_type not in VALID_CLOSURE_TYPES:
            raise ValueError(
                f"Unsupported holiday closure type: {closure_type}."
            )

        result[holiday_date] = holiday

    return result


def _build_adjusted_interval(
    start_date: date,
    session: dict,
    holidays: dict,
    exceptions: dict,
    tz: ZoneInfo,
):
    interval = _interval(
        start_date,
        session["open_time"],
        session["close_time"],
        bool(session["crosses_midnight"]),
        tz,
    )

    if interval is None:
        raise ValueError(
            f"Invalid trading session interval for {start_date}."
        )

    start, end = interval
    end_date = end.date()

    # Holidays affect the local dates covered by the session.
    for affected_date in {start_date, end_date}:
        holiday = holidays.get(affected_date)

        if holiday:
            closure_type = str(holiday["closure_type"]).upper()

            if closure_type == "FULL_DAY":
                return None

            if closure_type == "PARTIAL_DAY":
                raise ValueError(
                    f"Partial holiday on {affected_date} "
                    "requires an explicit session schedule."
                )

    # Exceptions on the session start date.
    start_exception = exceptions.get(start_date)

    if start_exception:
        exception_type = str(
            start_exception["exception_type"]
        ).upper()

        if exception_type == "FULL_CLOSURE":
            return None

        if exception_type == "CUSTOM_SESSION":
            # A custom session replaces the regular session
            # that would otherwise start on this date.
            return None

        if exception_type == "LATE_OPEN":
            exception_open = start_exception["open_time"]

            adjusted_start = datetime.combine(
                start_date,
                exception_open,
                tzinfo=tz,
            )

            start = max(start, adjusted_start)

        elif exception_type == "EARLY_CLOSE":
            exception_close = start_exception["close_time"]

            adjusted_end = datetime.combine(
                start_date,
                exception_close,
                tzinfo=tz,
            )

            end = min(end, adjusted_end)

    # Exceptions on the ending date of an overnight session.
    end_exception = exceptions.get(end_date)

    if end_exception and end_date != start_date:
        exception_type = str(
            end_exception["exception_type"]
        ).upper()

        if exception_type == "FULL_CLOSURE":
            return None

        if exception_type == "EARLY_CLOSE":
            exception_close = end_exception["close_time"]

            adjusted_end = datetime.combine(
                end_date,
                exception_close,
                tzinfo=tz,
            )

            end = min(end, adjusted_end)

        # LATE_OPEN and CUSTOM_SESSION apply to sessions
        # starting on their own date, not sessions started
        # on the previous date.

    if end <= start:
        return None

    return start, end


def resolve_from_calendar_data(
    calendar: dict | None,
    calendar_code: str,
    at: datetime,
) -> dict:
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError(
            "The reference datetime must be timezone-aware."
        )

    if calendar is None:
        return _result(
            "UNKNOWN",
            calendar_code,
            reason="NO_APPROVED_CALENDAR_VERSION",
        )

    try:
        tz = ZoneInfo(calendar["timezone_name"])
    except (ZoneInfoNotFoundError, KeyError, TypeError):
        return _result(
            "UNKNOWN",
            calendar_code,
            reason="INVALID_OR_MISSING_TIMEZONE",
        )

    local_at = at.astimezone(tz)
    local_date = local_at.date()
    local_clock = local_at.timetz().replace(tzinfo=None)

    version = calendar.get("version_number")
    sessions = calendar.get("sessions", [])
    holidays = calendar.get("holidays", [])
    exceptions = calendar.get("exceptions", [])

    try:
        holiday_lookup = _holiday_map(holidays)
        exception_lookup = _exception_map(exceptions)

        today_holiday = holiday_lookup.get(local_date)

        if today_holiday:
            closure_type = str(
                today_holiday["closure_type"]
            ).upper()

            if closure_type == "FULL_DAY":
                return _result(
                    "HOLIDAY",
                    calendar_code,
                    local_at,
                    version,
                    today_holiday.get("holiday_name")
                    or "FULL_DAY_HOLIDAY",
                )

            return _result(
                "UNKNOWN",
                calendar_code,
                local_at,
                version,
                "PARTIAL_HOLIDAY_REQUIRES_EXPLICIT_SESSION_SCHEDULE",
            )

        today_exception = exception_lookup.get(local_date)
        custom_interval = None

        if today_exception:
            exception_type = str(
                today_exception["exception_type"]
            ).upper()

            if exception_type == "FULL_CLOSURE":
                return _result(
                    "HOLIDAY",
                    calendar_code,
                    local_at,
                    version,
                    today_exception.get("exception_name")
                    or "FULL_CLOSURE",
                )

            if exception_type == "CUSTOM_SESSION":
                custom_interval = _interval(
                    local_date,
                    today_exception["open_time"],
                    today_exception["close_time"],
                    bool(today_exception["crosses_midnight"]),
                    tz,
                )

                if custom_interval is None:
                    return _result(
                        "UNKNOWN",
                        calendar_code,
                        local_at,
                        version,
                        "INVALID_CUSTOM_SESSION_INTERVAL",
                    )

                if custom_interval[0] <= local_at < custom_interval[1]:
                    return _result(
                        "OPEN",
                        calendar_code,
                        local_at,
                        version,
                        "CUSTOM_SESSION",
                    )

        if not sessions and custom_interval is None:
            return _result(
                "UNKNOWN",
                calendar_code,
                local_at,
                version,
                "NO_TRADING_SESSIONS_DEFINED",
            )

        active_session = False

        candidate_dates = (
            local_date - timedelta(days=1),
            local_date,
        )

        for start_date in candidate_dates:
            weekday = start_date.isoweekday()

            # A custom session replaces the regular session
            # starting on the same local date.
            start_exception = exception_lookup.get(start_date)

            if (
                start_exception
                and str(start_exception["exception_type"]).upper()
                == "CUSTOM_SESSION"
            ):
                continue

            for session in sessions:
                if int(session["weekday"]) != weekday:
                    continue

                adjusted_interval = _build_adjusted_interval(
                    start_date,
                    session,
                    holiday_lookup,
                    exception_lookup,
                    tz,
                )

                if adjusted_interval is None:
                    continue

                start, end = adjusted_interval

                if start <= local_at < end:
                    active_session = True
                    break

            if active_session:
                break

        if active_session:
            return _result(
                "OPEN",
                calendar_code,
                local_at,
                version,
                "WITHIN_SCHEDULED_SESSION",
            )

        if calendar.get("market_type") == "FUTURES":
            if (
                local_at.isoweekday() in {1, 2, 3, 4}
                and time(16, 0) <= local_clock < time(17, 0)
            ):
                return _result(
                    "BREAK",
                    calendar_code,
                    local_at,
                    version,
                    "COMEX_DAILY_MAINTENANCE_BREAK",
                )

        return _result(
            "CLOSED",
            calendar_code,
            local_at,
            version,
            "OUTSIDE_SCHEDULED_SESSIONS",
        )

    except (ValueError, KeyError, TypeError) as exc:
        return _result(
            "UNKNOWN",
            calendar_code,
            local_at,
            version,
            f"CALENDAR_DATA_ERROR: {exc}",
        )


class MarketSessionResolver:

    def resolve(
        self,
        calendar_code: str,
        at: datetime | None = None,
    ) -> dict:
        if at is None:
            at = datetime.now(timezone.utc)

        calendar = load_calendar(calendar_code, at)

        return resolve_from_calendar_data(
            calendar,
            calendar_code,
            at,
        )
