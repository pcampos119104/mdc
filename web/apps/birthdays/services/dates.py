"""Date and schedule helpers for birthday reports."""

from calendar import monthrange
from datetime import datetime, time

from django.utils import timezone


SCHEDULED_SEND_TIME = time(hour=2, minute=0)


def get_local_now(value=None):
    """Return an aware datetime converted to Django's configured timezone."""
    if value is None:
        return timezone.localtime(timezone.now())

    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.get_current_timezone())

    return timezone.localtime(value)


def calculate_month_period(reference_date):
    """Return the first and last days of the reference date's calendar month."""
    _, last_day = monthrange(reference_date.year, reference_date.month)
    return reference_date.replace(day=1), reference_date.replace(day=last_day)


def scheduled_datetime_for_period(period_end, send_day_of_month):
    """Schedule at 02:00, falling back to the last day of shorter months."""
    scheduled_date = period_end.replace(day=min(send_day_of_month, period_end.day))
    scheduled_naive = datetime.combine(scheduled_date, SCHEDULED_SEND_TIME)
    return timezone.make_aware(scheduled_naive, timezone.get_current_timezone())


def get_current_period_and_schedule(settings_obj, now=None):
    """Return current period and scheduled datetime for a settings object."""
    local_now = get_local_now(now)
    period_start, period_end = calculate_month_period(local_now.date())
    scheduled_at = scheduled_datetime_for_period(
        period_end,
        settings_obj.send_day_of_month,
    )
    return period_start, period_end, scheduled_at, local_now


def is_scheduled_report_due(settings_obj, now=None):
    """Return whether the current monthly report is due for automatic processing."""
    period_start, period_end, scheduled_at, local_now = get_current_period_and_schedule(
        settings_obj,
        now=now,
    )
    return local_now >= scheduled_at, period_start, period_end, scheduled_at, local_now
