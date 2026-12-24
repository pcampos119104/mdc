"""Reusable selectors for birthday reports."""

from datetime import timedelta

from django.db.models import Q

from apps.members.models import Member


def get_birthday_members_for_period(period_start, period_end):
    """Return active members whose birthday day/month is inside the period."""
    dates_by_month_day = {}
    current_date = period_end
    while current_date >= period_start:
        # Keep the latest occurrence of each birthday for multi-year periods.
        dates_by_month_day.setdefault((current_date.month, current_date.day), current_date)
        if current_date == period_start or len(dates_by_month_day) == 366:
            break
        current_date -= timedelta(days=1)

    birthday_filter = Q()
    for month, day in dates_by_month_day:
        birthday_filter |= Q(birth_date__month=month, birth_date__day=day)

    if not birthday_filter:
        return []

    members = list(
        Member.objects.church_members().filter(
            birthday_filter,
            birth_date__isnull=False,
            include_in_birthday_list=True,
            is_active=True,
        )
    )

    for member in members:
        member.birthday_occurrence = dates_by_month_day[
            (member.birth_date.month, member.birth_date.day)
        ]

    return sorted(
        members,
        key=lambda member: (member.birthday_occurrence, member.name.casefold()),
    )


def get_latest_birthday_reports(limit=5):
    """Return the latest generated birthday reports."""
    from .models import BirthdayReport

    return BirthdayReport.objects.order_by("-generated_at")[:limit]


def get_automatic_report_for_period(period_start, period_end):
    """Return the automatic report for a period, if it already exists."""
    from .models import BirthdayReport

    return BirthdayReport.objects.filter(
        period_start=period_start,
        period_end=period_end,
        is_automatic=True,
    ).first()
