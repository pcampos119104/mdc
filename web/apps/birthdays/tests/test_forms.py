"""Tests for birthday report settings forms."""

import pytest

from apps.birthdays.forms import BirthdayReportSettingsForm


def _settings_form_data(**overrides):
    """Return valid settings form data with optional overrides."""
    data = {
        "is_enabled": "on",
        "send_day_of_month": "31",
        "recipients_text": "leader@example.com\nsecretaria@example.com",
    }
    data.update(overrides)
    return data


def test_settings_form_normalizes_recipient_list():
    """Settings form should accept common separators for recipient e-mails."""
    form = BirthdayReportSettingsForm(
        data=_settings_form_data(
            recipients_text="leader@example.com, secretaria@example.com;pastor@example.com"
        )
    )

    assert form.is_valid()
    assert form.cleaned_data["send_day_of_month"] == 31
    assert form.cleaned_data["recipients_text"] == [
        "leader@example.com",
        "secretaria@example.com",
        "pastor@example.com",
    ]


def test_settings_form_rejects_invalid_recipient_email():
    """Settings form should reject invalid recipient e-mail addresses."""
    form = BirthdayReportSettingsForm(
        data=_settings_form_data(recipients_text="leader@example.com\ninvalid-email")
    )

    assert not form.is_valid()
    assert "recipients_text" in form.errors


def test_settings_form_requires_recipients_when_enabled():
    """Enabled automatic sending should require at least one recipient."""
    form = BirthdayReportSettingsForm(data=_settings_form_data(recipients_text=""))

    assert not form.is_valid()
    assert "recipients_text" in form.errors


def test_settings_form_allows_empty_recipients_when_disabled():
    """Disabled automatic sending should allow storing no recipients."""
    data = _settings_form_data(recipients_text="")
    data.pop("is_enabled")
    form = BirthdayReportSettingsForm(data=data)

    assert form.is_valid()
    assert form.cleaned_data["recipients_text"] == []


@pytest.mark.parametrize("day", ["0", "32"])
def test_settings_form_rejects_invalid_send_day(day):
    """Only calendar days from 1 to 31 are accepted."""
    form = BirthdayReportSettingsForm(data=_settings_form_data(send_day_of_month=day))

    assert not form.is_valid()
    assert "send_day_of_month" in form.errors
