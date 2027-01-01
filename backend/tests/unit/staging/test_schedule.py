# Copyright (c) 2026 LeastAction Labs, Inc.
# This file is part of LeastAction and is licensed under the
# LeastAction Sustainable Use License (see LICENSE.md) or, for files
# marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
# Use of this file outside those terms is not permitted.
from datetime import UTC, datetime

import pytest

from src.core.staging.schedule import ScheduleError, next_run, previous_run, to_utc_cron


@pytest.mark.parametrize(
    ("cron", "zone", "expected"),
    [
        ("0 6 * * *", "UTC", "0 6 * * *"),
        ("0 6 * * *", None, "0 6 * * *"),
        # Summer time (UTC+2) gives the earlier UTC time.
        ("0 6 * * *", "Europe/Berlin", "0 4 * * *"),
        ("0 6 * * *", "America/New_York", "0 10 * * *"),
        ("30 6 * * *", "Asia/Kolkata", "0 1 * * *"),
        ("0 6,18 * * *", "Europe/Berlin", "0 4,16 * * *"),
        ("15 * * * *", "Europe/Berlin", "15 * * * *"),
        ("0 1 * * 1", "Asia/Tokyo", "0 16 * * 0"),
        ("0 1 * * 1-5", "Asia/Tokyo", "0 16 * * 0,1,2,3,4"),
        ("0 22 * * 5", "America/New_York", "0 2 * * 6"),
    ],
)
def test_to_utc_cron(cron, zone, expected):
    assert to_utc_cron(cron, zone, 2026) == expected


@pytest.mark.parametrize(
    ("cron", "zone"),
    [
        ("0 1 1 * *", "Asia/Tokyo"),  # the day of the month would change
        ("0,30 6 * * *", "Asia/Kolkata"),  # 00:30 and 01:00 are not one cron
        ("0 6 * *", "UTC"),
        ("0 6 * * *", "Mars/Base"),
    ],
)
def test_schedules_that_cannot_be_converted(cron, zone):
    with pytest.raises(ScheduleError):
        to_utc_cron(cron, zone, 2026)


def test_next_and_previous_run():
    now = datetime(2026, 5, 2, 10, 0, tzinfo=UTC)
    assert next_run("0 6 * * *", "Europe/Berlin", now) == datetime(2026, 5, 3, 4, tzinfo=UTC)
    assert previous_run("0 4 * * *", now) == datetime(2026, 5, 2, 4, tzinfo=UTC)
    assert previous_run("0 10 * * *", now) == now
