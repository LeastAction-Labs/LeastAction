# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
"""Cron helpers. LeastAction schedules are in UTC; a pipeline's can have a time zone."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter


class ScheduleError(Exception):
    pass


def parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def next_run(cron: str, time_zone: str | None = None, now: datetime | None = None) -> datetime:
    zone = _zone(time_zone)
    local = (now or datetime.now(UTC)).astimezone(zone)
    try:
        return croniter(cron, local).get_next(datetime).astimezone(UTC)
    except (ValueError, KeyError) as e:
        raise ScheduleError(f"'{cron}' is not a valid schedule") from e


def previous_run(cron: str, now: datetime | None = None) -> datetime:
    """The latest scheduled time at or before now, in UTC."""
    try:
        moment = (now or datetime.now(UTC)) + timedelta(seconds=1)
        return croniter(cron, moment).get_prev(datetime).replace(microsecond=0)
    except (ValueError, KeyError) as e:
        raise ScheduleError(f"'{cron}' is not a valid schedule") from e


def to_utc_cron(cron: str, time_zone: str | None, year: int | None = None) -> str:
    """Convert a five-field cron with a time zone to UTC.

    With daylight saving the UTC time differs over the year. The earlier one is used: a
    validation that is due a little early waits for its step, one that is due after the
    run would miss it.
    """
    fields = cron.split()
    if len(fields) != 5:
        raise ScheduleError(f"'{cron}' must have five fields")
    zone = _zone(time_zone)
    year = year or datetime.now(UTC).year
    offsets = {
        int(datetime(year, month, 1, tzinfo=zone).utcoffset().total_seconds() // 60)
        for month in range(1, 13)
    }
    offset = max(offsets)  # the largest offset gives the earliest UTC time
    if offset == 0:
        return " ".join(fields)

    minute, hour, day, month, weekday = fields
    whole_hours = all(value % 60 == 0 for value in offsets)
    if hour == "*" and whole_hours:
        return " ".join(fields)
    try:
        minutes = [int(value) for value in minute.split(",")]
        hours = _expand(hour, 23)
    except ValueError as e:
        raise ScheduleError(
            f"'{cron}' in {time_zone} cannot be converted to UTC; set the schedule by hand"
        ) from e

    times = [(h * 60 + m - offset) for h in hours for m in minutes]
    days = {time // 1440 for time in times}
    utc_minutes = sorted({time % 60 for time in times})
    utc_hours = sorted({time % 1440 // 60 for time in times})
    crosses_midnight = days != {0}
    # A list of hours and minutes means every combination, so the shifted times must be one too.
    is_product = len(utc_minutes) * len(utc_hours) == len({time % 1440 for time in times})
    if not is_product or (crosses_midnight and (day != "*" or month != "*")):
        raise ScheduleError(
            f"'{cron}' in {time_zone} cannot be converted to UTC; set the schedule by hand"
        )
    if crosses_midnight and weekday != "*":
        if len(days) > 1:
            raise ScheduleError(
                f"'{cron}' in {time_zone} cannot be converted to UTC; set the schedule by hand"
            )
        shift = days.pop()
        try:
            shifted = sorted({(value + shift) % 7 for value in _expand(weekday, 7)})
        except ValueError as e:
            raise ScheduleError(
                f"'{cron}' in {time_zone} cannot be converted to UTC; set the schedule by hand"
            ) from e
        weekday = ",".join(str(value) for value in shifted)
    return " ".join(
        [
            ",".join(str(value) for value in utc_minutes),
            ",".join(str(value) for value in utc_hours),
            day,
            month,
            weekday,
        ]
    )


def _expand(field: str, highest: int) -> list[int]:
    values: set[int] = set()
    for part in field.split(","):
        part, _, step = part.partition("/")
        if part == "*":
            start, end = 0, highest
        elif "-" in part:
            start, end = (int(value) for value in part.split("-", 1))
        else:
            start = int(part)
            end = highest if step else start
        values.update(range(start, end + 1, int(step or 1)))
    if not values or max(values) > highest:
        raise ValueError(field)
    return sorted(values)


def _zone(time_zone: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(time_zone or "UTC")
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ScheduleError(f"Unknown time zone '{time_zone}'") from e
