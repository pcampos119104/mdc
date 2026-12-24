"""Tests for birthday report views."""

from datetime import date

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse
from pytest_django.asserts import assertTemplateUsed
from storages.backends.s3 import S3Storage

from apps.birthdays.models import BirthdayReport, BirthdayReportSettings
from apps.birthdays.services.reports import BirthdayReportResult
from apps.members.models import Member


def _create_user(django_user_model, *, is_staff=False):
    """Create a user for birthday view tests."""
    return django_user_model.objects.create_user(
        username="staff" if is_staff else "member",
        email="staff@example.com" if is_staff else "member@example.com",
        password="secret-pass-123",
        is_staff=is_staff,
    )


def _settings_post_data(**overrides):
    """Return valid settings POST data."""
    data = {
        "is_enabled": "on",
        "send_day_of_month": "15",
        "recipients_text": "leader@example.com",
        "action": "save",
    }
    data.update(overrides)
    return data


def _report_with_image():
    """Create a birthday report with a stored image."""
    report = BirthdayReport.objects.create(
        period_start=date(2026, 7, 20),
        period_end=date(2026, 7, 26),
        recipients=["leader@example.com"],
    )
    report.image.save(report.image_filename, ContentFile(b"jpeg-content"), save=True)
    return report


@pytest.mark.django_db
def test_birthday_settings_requires_staff_access(client, django_user_model):
    """Only staff users should access birthday settings."""
    url = reverse("birthdays:settings")

    anonymous_response = client.get(url)

    assert anonymous_response.status_code == 302
    assert anonymous_response.headers["Location"].startswith(reverse("account_login"))

    user = _create_user(django_user_model)
    client.force_login(user)
    forbidden_response = client.get(url)

    assert forbidden_response.status_code == 403

    staff_user = _create_user(django_user_model, is_staff=True)
    client.force_login(staff_user)
    response = client.get(url)

    assert response.status_code == 200
    content = response.content.decode()
    assert "Aniversariantes do mês" in content
    assert "Gerar e baixar" in content
    assert f'action="{reverse("birthdays:generate_once")}#geracao-avulsa"' in content


@pytest.mark.django_db
def test_birthday_settings_save_updates_singleton(client, django_user_model):
    """Settings page should save the singleton configuration."""
    staff_user = _create_user(django_user_model, is_staff=True)
    client.force_login(staff_user)

    response = client.post(reverse("birthdays:settings"), _settings_post_data())

    settings_obj = BirthdayReportSettings.get_solo()
    assert response.status_code == 302
    assert response.headers["Location"] == reverse("birthdays:settings")
    assert settings_obj.is_enabled is True
    assert settings_obj.send_day_of_month == 15
    assert settings_obj.recipients == ["leader@example.com"]


@pytest.mark.django_db
def test_generate_now_post_saves_settings_and_runs_manual_service(
    client,
    django_user_model,
    monkeypatch,
):
    """Generate now should be a POST action that saves settings before running."""
    staff_user = _create_user(django_user_model, is_staff=True)
    client.force_login(staff_user)
    captured = {}

    def fake_process_manual(settings_obj):
        """Capture settings passed to manual generation."""
        captured["recipients"] = list(settings_obj.recipients)
        return BirthdayReportResult(no_birthdays=True)

    monkeypatch.setattr(
        "apps.birthdays.views.process_manual_birthday_report",
        fake_process_manual,
    )

    response = client.post(
        reverse("birthdays:settings"),
        _settings_post_data(action="generate_now", recipients_text="manual@example.com"),
    )

    assert response.status_code == 302
    assert response.headers["Location"] == reverse("birthdays:history")
    assert captured["recipients"] == ["manual@example.com"]


@pytest.mark.django_db
def test_generate_once_requires_staff_and_post(client, django_user_model):
    """Only staff should be able to submit a one-off generation request."""
    url = reverse("birthdays:generate_once")
    response = client.post(url)
    assert response.status_code == 302
    assert response.headers["Location"].startswith(reverse("account_login"))

    client.force_login(_create_user(django_user_model))
    assert client.post(url).status_code == 403

    client.force_login(_create_user(django_user_model, is_staff=True))
    assert client.get(url).status_code == 405


@pytest.mark.django_db
def test_generate_once_downloads_selected_period(client, django_user_model, monkeypatch, mailoutbox):
    """Download a future multi-month report without changing settings or sending e-mail."""
    client.force_login(_create_user(django_user_model, is_staff=True))
    schedule = BirthdayReportSettings.get_solo()
    schedule.recipients = ["leader@example.com"]
    schedule.save()
    updated_at = schedule.updated_at
    Member.objects.create(name="Antes", birth_date=date(1990, 2, 28))
    Member.objects.create(name="Primeira", birth_date=date(1990, 3, 1))
    Member.objects.create(name="Última", birth_date=date(1990, 6, 30))
    Member.objects.create(name="Depois", birth_date=date(1990, 7, 1))

    def render_image(members, period_start, period_end, *, title):
        """Check inclusive dates and the members passed to the JPEG renderer."""
        assert period_start == date(2090, 3, 1)
        assert period_end == date(2090, 6, 30)
        assert [member.name for member in members] == ["Primeira", "Última"]
        assert title == "Próximos aniversariantes"
        return b"jpeg-content"

    monkeypatch.setattr("apps.birthdays.views.generate_birthday_report_image", render_image)
    response = client.post(
        reverse("birthdays:generate_once"),
        {"period_start": "2090-03-01", "period_end": "2090-06-30"},
    )

    assert response.status_code == 200
    assert response.headers["Content-Type"] == "image/jpeg"
    assert response.headers["Content-Disposition"] == (
        'attachment; filename="aniversariantes_2090-03-01_2090-06-30.jpg"'
    )
    assert b"".join(response.streaming_content) == b"jpeg-content"
    schedule.refresh_from_db()
    assert schedule.updated_at == updated_at
    assert not mailoutbox
    assert not BirthdayReport.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("period_start", "period_end", "error_field"),
    [
        ("2027-01-15", "2027-01-01", "period_end"),
        ("2027-02-30", "2027-03-01", "period_start"),
        ("", "2027-01-15", "period_start"),
    ],
)
def test_generate_once_rejects_invalid_period(
    client, django_user_model, period_start, period_end, error_field
):
    """Redisplay the settings page with a field error for invalid dates."""
    client.force_login(_create_user(django_user_model, is_staff=True))
    response = client.post(
        reverse("birthdays:generate_once"),
        {"period_start": period_start, "period_end": period_end},
    )

    assert response.status_code == 200
    assertTemplateUsed(response, "birthdays/settings.html")
    assert error_field in response.context["period_form"].errors
    assert f'value="{period_end}"' in response.content.decode()


@pytest.mark.django_db
def test_generate_once_shows_empty_period_message(client, django_user_model):
    """A valid single-day period with no birthdays should display a message."""
    client.force_login(_create_user(django_user_model, is_staff=True))
    response = client.post(
        reverse("birthdays:generate_once"),
        {"period_start": "2027-01-15", "period_end": "2027-01-15"},
    )

    assert response.status_code == 200
    assertTemplateUsed(response, "birthdays/settings.html")
    assert "Não há aniversariantes no período selecionado." in response.content.decode()


@pytest.mark.django_db
def test_generate_once_shows_rendering_error(client, django_user_model, monkeypatch):
    """A rendering error should preserve the form and show a usable message."""
    client.force_login(_create_user(django_user_model, is_staff=True))
    Member.objects.create(name="Maria", birth_date=date(1990, 1, 15))

    def fail_to_render(*args, **kwargs):
        """Simulate an unavailable browser."""
        raise RuntimeError("Browser unavailable")

    monkeypatch.setattr("apps.birthdays.views.generate_birthday_report_image", fail_to_render)
    response = client.post(
        reverse("birthdays:generate_once"),
        {"period_start": "2027-01-01", "period_end": "2027-01-15"},
    )

    assert response.status_code == 200
    assertTemplateUsed(response, "birthdays/settings.html")
    assert "Não foi possível gerar a imagem dos aniversariantes." in response.content.decode()


@pytest.mark.django_db
def test_birthday_history_lists_latest_five_reports(client, django_user_model):
    """History page should list only the latest five birthday reports."""
    staff_user = _create_user(django_user_model, is_staff=True)
    client.force_login(staff_user)
    for day in range(1, 7):
        BirthdayReport.objects.create(
            period_start=date(2026, 7, day),
            period_end=date(2026, 7, day + 6),
            member_count=day,
        )

    response = client.get(reverse("birthdays:history"))
    content = response.content.decode()

    assert response.status_code == 200
    assert response.content.count(b"aniversariante(s)") == 5
    assert "06/07/2026 a 12/07/2026" in content
    assert "2026-07-06" not in content


@pytest.mark.django_db
def test_birthday_history_opens_report_image_in_new_tab(client, django_user_model):
    """Report image links should open in a separate browser tab."""
    staff_user = _create_user(django_user_model, is_staff=True)
    client.force_login(staff_user)
    report = _report_with_image()

    response = client.get(reverse("birthdays:history"))
    content = response.content.decode()

    image_url = reverse("birthdays:image", args=[report.pk])
    assert response.status_code == 200
    assert (
        f'href="{image_url}" target="_blank" rel="noopener noreferrer"' in content
    )


@pytest.mark.django_db
def test_birthday_report_image_requires_staff_and_redirects_to_private_file(
    client,
    django_user_model,
    settings,
    tmp_path,
):
    """Report image view should redirect staff users to the stored file URL."""
    settings.MEDIA_ROOT = tmp_path
    report = _report_with_image()
    user = _create_user(django_user_model)
    client.force_login(user)

    forbidden_response = client.get(reverse("birthdays:image", args=[report.pk]))

    assert forbidden_response.status_code == 403

    staff_user = _create_user(django_user_model, is_staff=True)
    client.force_login(staff_user)
    response = client.get(reverse("birthdays:image", args=[report.pk]))

    assert response.status_code == 302
    assert response.headers["Location"] == report.image.url

    download_response = client.get(reverse("birthdays:image_download", args=[report.pk]))

    assert download_response.status_code == 200
    assert download_response.headers["Content-Type"] == "image/jpeg"
    assert download_response.headers["Content-Disposition"] == (
        f'attachment; filename="{report.image_filename}"'
    )


@pytest.mark.django_db
def test_birthday_report_download_redirects_to_presigned_s3_url(
    client,
    django_user_model,
    monkeypatch,
    settings,
    tmp_path,
):
    """S3 downloads should not open the report through Django storage."""
    class PresignedS3Storage(S3Storage):
        """S3 storage double that records presigned URL parameters."""

        calls: list[tuple[str, dict[str, str] | None]] = []

        def url(self, name, parameters=None, expire=None, http_method=None):
            """Return a deterministic URL for download assertions."""
            self.calls.append((name, parameters))
            return f"https://s3.example.com/{name}?signature=example"

    settings.MEDIA_ROOT = tmp_path
    report = _report_with_image()
    storage = object.__new__(PresignedS3Storage)
    storage.calls = []
    monkeypatch.setattr(BirthdayReport._meta.get_field("image"), "storage", storage)
    staff_user = _create_user(django_user_model, is_staff=True)
    client.force_login(staff_user)

    response = client.get(reverse("birthdays:image_download", args=[report.pk]))

    assert response.status_code == 302
    assert response.headers["Location"] == (
        f"https://s3.example.com/{report.image.name}?signature=example"
    )
    assert storage.calls == [
        (
            report.image.name,
            {
                "ResponseContentDisposition": (
                    f'attachment; filename="{report.image_filename}"'
                ),
                "ResponseContentType": "image/jpeg",
            },
        )
    ]


@pytest.mark.django_db
def test_resend_accepts_only_post_and_uses_service(
    client,
    django_user_model,
    monkeypatch,
    settings,
    tmp_path,
):
    """Re-send action should reject GET and call the service on POST."""
    settings.MEDIA_ROOT = tmp_path
    staff_user = _create_user(django_user_model, is_staff=True)
    client.force_login(staff_user)
    report = _report_with_image()
    captured = {}

    get_response = client.get(reverse("birthdays:resend", args=[report.pk]))
    assert get_response.status_code == 405

    def fake_resend(report_to_resend):
        """Capture the report passed to the resend service."""
        captured["pk"] = report_to_resend.pk
        return BirthdayReportResult(report=report_to_resend, email_sent=True)

    monkeypatch.setattr("apps.birthdays.views.resend_birthday_report", fake_resend)

    post_response = client.post(reverse("birthdays:resend", args=[report.pk]))

    assert post_response.status_code == 302
    assert post_response.headers["Location"] == reverse("birthdays:history")
    assert captured["pk"] == report.pk
