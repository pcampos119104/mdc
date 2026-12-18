"""Tests for birthday report date calculations."""

from datetime import date, time, timedelta, timezone as datetime_timezone

import pytest
from django.utils import timezone

from apps.birthdays.models import BirthdayReportSettings
from apps.birthdays.services.dates import (
    calculate_month_period,
    is_scheduled_report_due,
    scheduled_datetime_for_period,
)


@pytest.mark.parametrize(
    ("reference_date", "last_day"),
    [
        (date(2026, 2, 15), 28),
        (date(2028, 2, 15), 29),
        (date(2026, 4, 30), 30),
        (date(2026, 12, 31), 31),
        (date(2027, 1, 1), 31),
    ],
)
def test_calculate_month_period(reference_date, last_day):
    """Each report should stay within its calendar month."""
    period_start, period_end = calculate_month_period(reference_date)

    assert period_start == reference_date.replace(day=1)
    assert period_end == reference_date.replace(day=last_day)


def test_scheduled_datetime_uses_configured_timezone():
    """Scheduled datetime should be aware in Django's active timezone."""
    with timezone.override("America/Sao_Paulo"):
        scheduled_at = scheduled_datetime_for_period(
            date(2026, 7, 31),
            send_day_of_month=22,
        )

    assert scheduled_at.utcoffset() == timedelta(hours=-3)
    assert scheduled_at.date() == date(2026, 7, 22)
    assert scheduled_at.time() == time(2, 0)


@pytest.mark.parametrize("year, last_day", [(2026, 28), (2028, 29)])
def test_is_scheduled_report_due_on_last_day_of_short_month(year, last_day):
    """A send day of 31 should wait until 02:00 on the last day of February."""
    settings_obj = BirthdayReportSettings(
        is_enabled=True,
        send_day_of_month=31,
        recipients=["leader@example.com"],
    )

    with timezone.override("UTC"):
        scheduled_at = timezone.datetime(
            year, 2, last_day, 2, 0, tzinfo=datetime_timezone.utc
        )
        before_due, *_ = is_scheduled_report_due(
            settings_obj, now=scheduled_at - timedelta(minutes=1)
        )
        after_due, *_ = is_scheduled_report_due(settings_obj, now=scheduled_at)
        next_month_due, *_ = is_scheduled_report_due(
            settings_obj, now=scheduled_at + timedelta(days=1)
        )

    assert before_due is False
    assert after_due is True
    assert next_month_due is False
