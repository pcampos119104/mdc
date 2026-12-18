"""Tests for the scheduled birthday report management command."""

from datetime import date, datetime, timezone as datetime_timezone
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.birthdays.models import BirthdayReport, BirthdayReportSettings
from apps.birthdays.services import reports as report_services
from apps.members.models import Member


def _configure_due_settings(monkeypatch, **overrides):
    """Freeze the clock on a day when the default schedule is due."""
    now = datetime(2026, 7, 15, 12, tzinfo=datetime_timezone.utc)
    monkeypatch.setattr(timezone, "now", lambda: now)
    defaults = {
        "is_enabled": True,
        "recipients": ["leader@example.com"],
    }
    defaults.update(overrides)
    return BirthdayReportSettings.objects.create(**defaults)


def _patch_generation_success(monkeypatch):
    """Patch command dependencies so image generation succeeds."""
    monkeypatch.setattr(
        report_services,
        "generate_birthday_report_image",
        lambda members, period_start, period_end: b"jpeg-content",
    )


@pytest.mark.django_db
def test_process_scheduled_birthday_skips_when_feature_disabled():
    """Command should log a skipped execution when the feature is disabled."""
    BirthdayReportSettings.get_solo()
    stdout = StringIO()

    call_command("process_scheduled_birthday", stdout=stdout)

    assert "Execução ignorada" in stdout.getvalue()
    assert "Funcionalidade desativada" in stdout.getvalue()


@pytest.mark.django_db
def test_process_scheduled_birthday_skips_before_scheduled_day_or_time(monkeypatch):
    """Command should skip when the current period is not due yet."""
    _configure_due_settings(monkeypatch, send_day_of_month=16)
    stdout = StringIO()

    call_command("process_scheduled_birthday", stdout=stdout)

    assert "Execução ignorada" in stdout.getvalue()
    assert "Ainda não chegou" in stdout.getvalue()


@pytest.mark.django_db
def test_process_scheduled_birthday_skips_existing_automatic_report(monkeypatch):
    """Command should not create a duplicate automatic report for the period."""
    _configure_due_settings(monkeypatch)
    BirthdayReport.objects.create(
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 31),
        is_automatic=True,
    )
    _patch_generation_success(monkeypatch)
    stdout = StringIO()

    call_command("process_scheduled_birthday", stdout=stdout)

    assert "Execução ignorada" in stdout.getvalue()
    assert "já foi processado" in stdout.getvalue()
    assert BirthdayReport.objects.count() == 1


@pytest.mark.django_db
def test_process_scheduled_birthday_sends_due_report(monkeypatch, settings, tmp_path):
    """Command should create a report and send e-mail when due."""
    settings.MEDIA_ROOT = tmp_path
    _configure_due_settings(monkeypatch)
    Member.objects.create(name="Maria Silva", birth_date=date(1990, 7, 1))
    Member.objects.create(name="Ana Silva", birth_date=date(1990, 7, 31))
    Member.objects.create(name="Fora de julho", birth_date=date(1990, 8, 1))
    weekly_report = BirthdayReport.objects.create(
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 7),
        is_automatic=True,
    )
    _patch_generation_success(monkeypatch)
    monkeypatch.setattr(
        report_services,
        "send_birthday_report_email",
        lambda report, image_content=None: timezone.now(),
    )
    stdout = StringIO()

    call_command("process_scheduled_birthday", stdout=stdout)

    report = BirthdayReport.objects.exclude(pk=weekly_report.pk).get()
    assert "Relatório criado" in stdout.getvalue()
    assert "E-mail enviado" in stdout.getvalue()
    assert report.send_status == BirthdayReport.SendStatus.SENT
    assert report.is_automatic is True
    assert report.period_start == date(2026, 7, 1)
    assert report.period_end == date(2026, 7, 31)
    assert report.member_count == 2


@pytest.mark.django_db
def test_process_scheduled_birthday_logs_email_failure(monkeypatch, settings, tmp_path):
    """Command should keep report and log failure when e-mail sending fails."""
    settings.MEDIA_ROOT = tmp_path
    _configure_due_settings(monkeypatch)
    Member.objects.create(name="Maria Silva", birth_date=date(1990, 7, 15))
    _patch_generation_success(monkeypatch)

    def failing_send(report, image_content=None):
        """Raise an e-mail failure for command tests."""
        raise RuntimeError("SMTP indisponível")

    monkeypatch.setattr(report_services, "send_birthday_report_email", failing_send)
    stdout = StringIO()
    stderr = StringIO()

    call_command("process_scheduled_birthday", stdout=stdout, stderr=stderr)

    report = BirthdayReport.objects.get()
    assert "Relatório criado" in stdout.getvalue()
    assert "Falha no envio" in stderr.getvalue()
    assert report.send_status == BirthdayReport.SendStatus.FAILED
    assert report.image
