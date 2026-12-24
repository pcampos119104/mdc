"""Views for birthday report settings, history and actions."""

import logging
from io import BytesIO

from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from storages.backends.s3 import S3Storage

from .forms import BirthdayReportPeriodForm, BirthdayReportSettingsForm
from .models import BirthdayReport, BirthdayReportSettings
from .permissions import birthday_admin_required
from .selectors import get_birthday_members_for_period, get_latest_birthday_reports
from .services.images import generate_birthday_report_image
from .services.reports import process_manual_birthday_report, resend_birthday_report

logger = logging.getLogger(__name__)


def _add_report_result_messages(request, result, *, manual=False, resend=False):
    """Add user-facing feedback for a report processing result."""
    if result.no_birthdays:
        messages.info(request, "Não existem aniversariantes no período configurado.")
        return

    if result.generation_failed:
        messages.error(request, "Erro ao gerar a imagem dos aniversariantes.")
        return

    if result.image_created and not resend:
        messages.success(request, "Imagem dos aniversariantes criada e salva.")

    if result.email_sent:
        if resend:
            messages.success(request, "E-mail reenviado com sucesso.")
        else:
            messages.success(request, "E-mail enviado com sucesso.")
        return

    if result.email_failed:
        if resend:
            messages.error(request, "Falha ao reenviar o e-mail. A imagem foi preservada.")
        elif manual:
            messages.error(request, "A imagem foi criada, mas o envio do e-mail falhou.")
        else:
            messages.error(request, "Falha ao enviar o e-mail do relatório.")


@birthday_admin_required
def birthday_settings(request):
    """Display and update birthday report settings, including manual generation."""
    settings_obj = BirthdayReportSettings.get_solo()

    if request.method == "POST":
        form = BirthdayReportSettingsForm(request.POST, instance=settings_obj)
        if form.is_valid():
            settings_obj = form.save()
            action = request.POST.get("action", "save")
            if action == "generate_now":
                result = process_manual_birthday_report(settings_obj)
                _add_report_result_messages(request, result, manual=True)
                return redirect("birthdays:history")

            messages.success(request, "Configurações dos aniversariantes salvas.")
            return redirect("birthdays:settings")
    else:
        form = BirthdayReportSettingsForm(instance=settings_obj)

    return _render_birthday_settings(request, form, BirthdayReportPeriodForm())


def _render_birthday_settings(request, form, period_form):
    """Render the settings page with both independent forms."""
    return render(
        request,
        "birthdays/settings.html",
        {
            "form": form,
            "period_form": period_form,
            "latest_reports": get_latest_birthday_reports(),
        },
    )


@birthday_admin_required
@require_POST
@never_cache
def birthday_report_generate_once(request):
    """Generate and download an image for the chosen period without sending e-mail."""
    period_form = BirthdayReportPeriodForm(request.POST)
    if period_form.is_valid():
        period_start = period_form.cleaned_data["period_start"]
        period_end = period_form.cleaned_data["period_end"]
        members = get_birthday_members_for_period(period_start, period_end)

        if not members:
            period_form.add_error(None, "Não há aniversariantes no período selecionado.")
        else:
            try:
                image = generate_birthday_report_image(
                    members, period_start, period_end, title="Próximos aniversariantes"
                )
            except Exception:
                logger.exception("Failed to generate a one-off birthday report")
                period_form.add_error(None, "Não foi possível gerar a imagem dos aniversariantes.")
            else:
                return FileResponse(
                    BytesIO(image),
                    as_attachment=True,
                    filename=f"aniversariantes_{period_start.isoformat()}_{period_end.isoformat()}.jpg",
                    content_type="image/jpeg",
                )

    form = BirthdayReportSettingsForm(instance=BirthdayReportSettings.get_solo())
    return _render_birthday_settings(request, form, period_form)


@birthday_admin_required
def birthday_report_history(request):
    """List the latest generated birthday reports."""
    return render(
        request,
        "birthdays/history.html",
        {
            "reports": get_latest_birthday_reports(),
        },
    )


def _open_report_image(report):
    """Open a report image for secure authenticated delivery."""
    if not report.image:
        raise Http404("Relatório sem imagem gerada.")
    try:
        report.image.open("rb")
    except OSError as exc:
        raise Http404("Imagem do relatório não encontrada.") from exc
    return report.image


@birthday_admin_required
def birthday_report_image(request, pk):
    """Display a generated birthday report image to an authorized user."""
    report = get_object_or_404(BirthdayReport, pk=pk)
    if not report.image:
        raise Http404("Relatório sem imagem gerada.")
    return redirect(report.image.url)


@birthday_admin_required
def birthday_report_image_download(request, pk):
    """Download a generated birthday report image to an authorized user."""
    report = get_object_or_404(BirthdayReport, pk=pk)
    if not report.image:
        raise Http404("Relatório sem imagem gerada.")
    if isinstance(report.image.storage, S3Storage):
        return redirect(
            report.image.storage.url(
                report.image.name,
                parameters={
                    "ResponseContentDisposition": (
                        f'attachment; filename="{report.image_filename}"'
                    ),
                    "ResponseContentType": "image/jpeg",
                },
            )
        )

    return FileResponse(
        _open_report_image(report),
        as_attachment=True,
        filename=report.image_filename,
        content_type="image/jpeg",
    )


@birthday_admin_required
@require_POST
def birthday_report_resend(request, pk):
    """Resend a stored birthday report image to its preserved recipients."""
    report = get_object_or_404(BirthdayReport, pk=pk)
    result = resend_birthday_report(report)
    _add_report_result_messages(request, result, resend=True)
    return redirect("birthdays:history")
