"""Tests for Natal Feliz forms."""

from datetime import date

import pytest

from apps.christmas.forms import (
    ChildForm,
    ChristmasEventForm,
    ChristmasSponsorForm,
    ChristmasSponsorshipForm,
)
from apps.christmas.models import Child, ChristmasEvent, ChristmasSponsorship
from apps.members.models import Member


@pytest.mark.django_db
def test_child_form_accepts_brazilian_date_and_saves_child():
    """Child form should parse Brazilian dates and create a child."""
    form = ChildForm(
        data={
            "name": "Ana Silva",
            "mother_name": "Maria Silva",
            "contact_phone": "(41) 99999-1234",
            "birth_date": "12/05/2018",
            "clothing_size": "8",
            "referred_by": "Diácona Marta",
        }
    )

    assert form.is_valid(), form.errors
    child = form.save()
    assert child.birth_date == date(2018, 5, 12)
    assert child.clothing_size == 8
    assert child.contact_phone == "41999991234"
    assert child.referred_by == "Diácona Marta"


def test_christmas_forms_configure_date_mask_widgets():
    """Christmas date widgets should expose the client-side mask settings."""
    child_form = ChildForm()
    event_form = ChristmasEventForm()

    assert child_form.fields["birth_date"].widget.attrs["date_mask"] is True
    assert child_form.fields["birth_date"].widget.attrs["maxlength"] == "10"
    assert event_form.fields["event_date"].widget.attrs["date_mask"] is True
    assert event_form.fields["event_date"].widget.attrs["maxlength"] == "10"


def test_child_form_requires_all_fields_with_portuguese_messages():
    """Child form should report required fields in Portuguese."""
    form = ChildForm(data={})

    assert not form.is_valid()
    assert form.errors["name"] == ["Informe o nome da criança."]
    assert form.errors["mother_name"] == ["Informe o nome da mãe."]
    assert form.errors["birth_date"] == ["Informe a data de nascimento."]
    assert form.errors["clothing_size"] == ["Informe o tamanho da roupa."]


def test_child_form_rejects_invalid_birth_date():
    """Child form should reject malformed birth dates in Portuguese."""
    form = ChildForm(
        data={
            "name": "Ana Silva",
            "mother_name": "Maria Silva",
            "birth_date": "31/02/2018",
            "clothing_size": "8",
        }
    )

    assert not form.is_valid()
    assert form.errors["birth_date"] == [
        "Informe uma data válida no formato dd/mm/aaaa."
    ]


def test_child_form_rejects_non_numeric_clothing_size():
    """Child form should accept only numeric clothing sizes."""
    form = ChildForm(
        data={
            "name": "Ana Silva",
            "mother_name": "Maria Silva",
            "birth_date": "12/05/2018",
            "clothing_size": "P",
        }
    )

    assert not form.is_valid()
    assert form.errors["clothing_size"] == ["Informe um tamanho de roupa válido."]


def test_child_form_rejects_invalid_contact_phone():
    """Child form should reject a contact phone outside the supported length."""
    form = ChildForm(
        data={
            "name": "Ana Silva",
            "mother_name": "Maria Silva",
            "contact_phone": "123-4567",
            "birth_date": "12/05/2018",
            "clothing_size": "8",
        }
    )

    assert not form.is_valid()
    assert form.errors["contact_phone"] == [
        "Informe um telefone com 8 a 15 dígitos."
    ]


@pytest.mark.django_db
def test_event_form_accepts_brazilian_date_and_time():
    """Event form should parse and save Brazilian schedule values."""
    form = ChristmasEventForm(
        data={
            "name": "Natal Feliz 2026",
            "event_date": "20/12/2026",
            "event_time": "14:30",
            "label_note": "Entregar o presente sem embalagem.",
        }
    )

    assert form.is_valid(), form.errors
    event = form.save()
    assert event.event_date == date(2026, 12, 20)
    assert event.event_time.strftime("%H:%M") == "14:30"
    assert event.label_note == "Entregar o presente sem embalagem."


def test_event_form_requires_all_fields_with_portuguese_messages():
    """Event form should report required fields in Portuguese."""
    form = ChristmasEventForm(data={})

    assert not form.is_valid()
    assert form.errors["name"] == ["Informe o nome do evento."]
    assert form.errors["event_date"] == ["Informe a data do evento."]
    assert form.errors["event_time"] == ["Informe o horário do evento."]


def test_event_form_rejects_label_note_longer_than_100_characters():
    """Event form should enforce the printable note length in Portuguese."""
    form = ChristmasEventForm(
        data={
            "name": "Natal Feliz 2026",
            "event_date": "20/12/2026",
            "event_time": "14:30",
            "label_note": "a" * 101,
        }
    )

    assert not form.is_valid()
    assert form.errors["label_note"] == [
        "A observação deve ter no máximo 100 caracteres."
    ]


@pytest.mark.django_db
def test_sponsorship_form_saves_valid_relationship():
    """Sponsorship form should create a relationship for the selected event."""
    event = ChristmasEvent.objects.create(
        name="Natal Feliz 2026",
        event_date=date(2026, 12, 20),
        event_time="14:30",
    )
    sponsor = Member.objects.create(name="João Santos")
    child = Child.objects.create(
        name="Ana Silva",
        mother_name="Maria Silva",
        birth_date=date(2018, 5, 12),
    )
    form = ChristmasSponsorshipForm(
        data={"sponsor": sponsor.pk, "child": child.pk},
        event=event,
    )

    assert form.is_valid(), form.errors
    sponsorship = form.save()
    assert sponsorship.sponsor == sponsor
    assert sponsorship.child == child
    assert sponsorship.event == event


@pytest.mark.django_db
def test_sponsorship_form_lists_active_members_and_natal_feliz_registrations():
    """Sponsor choices should include active members and external campaign sponsors."""
    active_member = Member.objects.create(name="Ativo")
    external_sponsor = Member.objects.create(
        name="Padrinho externo",
        registration_type=Member.RegistrationType.CHRISTMAS,
    )
    Member.objects.create(name="Inativo", is_active=False, inactive_reason="Mudança")
    Member.objects.create(
        name="Padrinho externo inativo",
        registration_type=Member.RegistrationType.CHRISTMAS,
        is_active=False,
        inactive_reason="Não participará",
    )
    removed_member = Member.objects.create(name="Removido")
    removed_member.delete()

    event = ChristmasEvent.objects.create(
        name="Natal Feliz 2026",
        event_date=date(2026, 12, 20),
        event_time="14:30",
    )
    form = ChristmasSponsorshipForm(event=event)

    assert list(form.fields["sponsor"].queryset) == [active_member, external_sponsor]


@pytest.mark.django_db
def test_sponsorship_form_lists_only_children_available_for_event():
    """Child choices should omit children already sponsored in the event."""
    event = ChristmasEvent.objects.create(
        name="Natal Feliz 2026",
        event_date=date(2026, 12, 20),
        event_time="14:30",
    )
    other_event = ChristmasEvent.objects.create(
        name="Natal Feliz 2025",
        event_date=date(2025, 12, 20),
        event_time="14:30",
    )
    sponsor = Member.objects.create(name="João Santos")
    sponsored_child = Child.objects.create(
        name="Ana Silva",
        mother_name="Maria Silva",
        birth_date=date(2018, 5, 12),
    )
    available_child = Child.objects.create(
        name="Beatriz Souza",
        mother_name="Clara Souza",
        birth_date=date(2019, 6, 15),
    )
    child_from_other_event = Child.objects.create(
        name="Carla Lima",
        mother_name="Paula Lima",
        birth_date=date(2020, 7, 18),
    )
    ChristmasSponsorship.objects.create(
        event=event,
        sponsor=sponsor,
        child=sponsored_child,
    )
    ChristmasSponsorship.objects.create(
        event=other_event,
        sponsor=sponsor,
        child=child_from_other_event,
    )

    form = ChristmasSponsorshipForm(event=event)

    assert list(form.fields["child"].queryset) == [
        available_child,
        child_from_other_event,
    ]


@pytest.mark.django_db
def test_sponsorship_form_keeps_current_child_available_when_editing():
    """Editing should retain the current child while omitting other sponsored ones."""
    event = ChristmasEvent.objects.create(
        name="Natal Feliz 2026",
        event_date=date(2026, 12, 20),
        event_time="14:30",
    )
    sponsor = Member.objects.create(name="João Santos")
    current_child = Child.objects.create(
        name="Ana Silva",
        mother_name="Maria Silva",
        birth_date=date(2018, 5, 12),
    )
    other_child = Child.objects.create(
        name="Beatriz Souza",
        mother_name="Clara Souza",
        birth_date=date(2019, 6, 15),
    )
    sponsorship = ChristmasSponsorship.objects.create(
        event=event,
        sponsor=sponsor,
        child=current_child,
    )
    ChristmasSponsorship.objects.create(
        event=event,
        sponsor=Member.objects.create(name="Paulo Lima"),
        child=other_child,
    )

    form = ChristmasSponsorshipForm(instance=sponsorship, event=event)

    assert list(form.fields["child"].queryset) == [current_child]


@pytest.mark.django_db
def test_christmas_sponsor_form_saves_indication_and_forces_special_type():
    """External sponsor form should save only supported Natal Feliz data."""
    form = ChristmasSponsorForm(
        data={
            "name": "Joana Externa",
            "phone": "(11) 99999-9999",
            "referred_by": "Pastora Maria",
            "is_active": "on",
        }
    )

    assert form.is_valid(), form.errors
    sponsor = form.save()
    assert sponsor.phone == "11999999999"
    assert sponsor.referred_by == "Pastora Maria"
    assert sponsor.cpf is None
    assert sponsor.email == ""
    assert sponsor.registration_type == Member.RegistrationType.CHRISTMAS
    assert sponsor.is_church_member is False
    assert sponsor.include_in_birthday_list is False


def test_christmas_sponsor_form_does_not_expose_cpf_or_email():
    """External sponsor registrations should not collect CPF or email."""
    form = ChristmasSponsorForm()

    assert "cpf" not in form.fields
    assert "email" not in form.fields


@pytest.mark.django_db
def test_sponsorship_form_rejects_second_sponsor_for_child_in_same_event():
    """Sponsorship form should explain the child and event uniqueness rule."""
    event = ChristmasEvent.objects.create(
        name="Natal Feliz 2026",
        event_date=date(2026, 12, 20),
        event_time="14:30",
    )
    first_sponsor = Member.objects.create(name="João Santos")
    second_sponsor = Member.objects.create(name="Paulo Lima")
    child = Child.objects.create(
        name="Ana Silva",
        mother_name="Maria Silva",
        birth_date=date(2018, 5, 12),
    )
    ChristmasSponsorship.objects.create(
        event=event,
        sponsor=first_sponsor,
        child=child,
    )

    form = ChristmasSponsorshipForm(
        data={"sponsor": second_sponsor.pk, "child": child.pk},
        event=event,
    )

    assert not form.is_valid()
    assert form.errors["child"] == [
        "Esta criança já possui um padrinho neste evento."
    ]


@pytest.mark.django_db
def test_sponsorship_form_allows_same_child_in_another_event():
    """Sponsorship form should allow a child to join another event."""
    first_event = ChristmasEvent.objects.create(
        name="Primeiro evento",
        event_date=date(2026, 12, 20),
        event_time="14:30",
    )
    second_event = ChristmasEvent.objects.create(
        name="Segundo evento",
        event_date=date(2027, 12, 20),
        event_time="14:30",
    )
    first_sponsor = Member.objects.create(name="João Santos")
    second_sponsor = Member.objects.create(name="Paulo Lima")
    child = Child.objects.create(
        name="Ana Silva",
        mother_name="Maria Silva",
        birth_date=date(2018, 5, 12),
    )
    ChristmasSponsorship.objects.create(
        event=first_event,
        sponsor=first_sponsor,
        child=child,
    )

    form = ChristmasSponsorshipForm(
        data={"sponsor": second_sponsor.pk, "child": child.pk},
        event=second_event,
    )

    assert form.is_valid(), form.errors
