"""Tests for members app models."""

from datetime import date
from importlib import import_module
from io import BytesIO

import pytest
from django.apps import apps as django_apps
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from PIL import Image

from apps.members.models import Address, Member


def _image_upload(name="member.png", size=(1200, 800), image_format="PNG"):
    """Return an in-memory image upload for model tests."""
    image_content = BytesIO()
    Image.new("RGB", size, (29, 78, 216)).save(image_content, format=image_format)
    return SimpleUploadedFile(
        name,
        image_content.getvalue(),
        content_type=f"image/{image_format.lower()}",
    )


@pytest.mark.django_db
def test_member_can_be_created_with_initial_fields():
    """Member should persist the initial registration fields."""
    member = Member.objects.create(
        name="Ailton Quaresma Trindade Junior",
        registration_type=Member.RegistrationType.LEADERSHIP,
        classifications=[
            Member.Classification.WORSHIP,
            Member.Classification.PASTORAL,
            Member.Classification.VOLUNTEER,
        ],
        cpf="22406088898",
        birth_date=date(1982, 3, 29),
        baptism_date=date(1999, 6, 12),
        acclamation_date=date(2020, 8, 9),
        sex=Member.Sex.MALE,
        birthplace="Sao Paulo SP",
        profession="Professor",
        email="ailtontrindade84@gmail.com",
        phone="11970478945",
        father_name="Ailton Quaresma Trindade",
        mother_name="Josefa Pinheiro dos Santos",
        spouse_name="Walquiria Batista dos Santos",
        marital_status=Member.MaritalStatus.MARRIED,
        marriage_date=date(2010, 5, 1),
    )

    member.full_clean()
    assert member.pk is not None
    assert member.is_church_member is True
    assert member.baptism_date == date(1999, 6, 12)
    assert member.acclamation_date == date(2020, 8, 9)
    assert member.is_active is True
    assert member.include_in_birthday_list is True
    assert member.profession == "Professor"
    assert member.phone == "11970478945"
    assert member.get_registration_type_display() == "Liderança"
    assert member.get_classifications_display() == "Louvor, Pastoral, Voluntário"
    assert str(member) == member.name


@pytest.mark.django_db
def test_member_record_can_represent_a_non_member():
    """Natal Feliz records should represent people who are not church members."""
    person = Member.objects.create(
        name="Visitante da Campanha",
        registration_type=Member.RegistrationType.CHRISTMAS,
    )

    person.full_clean()

    assert person.is_church_member is False
    assert person.include_in_birthday_list is False
    assert person.get_registration_type_display() == "Cadastro Natal Feliz"


@pytest.mark.django_db
def test_external_sponsor_contacts_are_cleared_by_migration():
    """Contact cleanup migration should affect only Natal Feliz registrations."""
    church_member = Member.objects.create(
        name="Membro da igreja",
        cpf="12345678901",
        email="membro@example.com",
    )
    sponsor = Member.objects.create(
        name="Padrinho externo",
        registration_type=Member.RegistrationType.CHRISTMAS,
        cpf="10987654321",
        email="padrinho@example.com",
    )
    migration = import_module("apps.members.migrations.0003_member_referred_by")

    migration.clear_external_sponsor_contacts(django_apps, None)

    church_member.refresh_from_db()
    sponsor.refresh_from_db()
    assert church_member.cpf == "12345678901"
    assert church_member.email == "membro@example.com"
    assert sponsor.cpf is None
    assert sponsor.email == ""


@pytest.mark.django_db
def test_member_query_scopes_separate_church_members_and_christmas_sponsors():
    """Member scopes should keep special registrations out of church features."""
    church_member = Member.objects.create(name="Membro da igreja")
    external_sponsor = Member.objects.create(
        name="Padrinho externo",
        registration_type=Member.RegistrationType.CHRISTMAS,
    )
    inactive_sponsor = Member.objects.create(
        name="Padrinho inativo",
        registration_type=Member.RegistrationType.CHRISTMAS,
        is_active=False,
        inactive_reason="Não participará",
    )

    assert list(Member.objects.church_members()) == [church_member]
    assert list(Member.objects.christmas_registrations()) == [
        external_sponsor,
        inactive_sponsor,
    ]
    assert list(Member.objects.eligible_christmas_sponsors()) == [
        church_member,
        external_sponsor,
    ]


@pytest.mark.django_db
def test_member_registration_type_and_membership_cannot_diverge():
    """Database constraint should preserve the registration membership invariant."""
    member = Member.objects.create(name="Membro da igreja")

    with pytest.raises(IntegrityError), transaction.atomic():
        Member.objects.filter(pk=member.pk).update(is_church_member=False)


@pytest.mark.django_db
def test_member_cpf_is_unique_when_present_and_optional_when_empty():
    """CPF should be unique only when it is informed."""
    Member.objects.create(name="Membro sem CPF")
    Member.objects.create(name="Outro membro sem CPF")
    Member.objects.create(name="Membro com CPF", cpf="12345678901")

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Member.objects.create(name="CPF duplicado", cpf="12345678901")


def test_member_rejects_invalid_structured_values():
    """Structured member fields should validate constrained values."""
    member = Member(
        name="Maria Silva",
        cpf="123",
        sex="outro",
        registration_type="visitante",
        classifications=["invalid"],
    )

    with pytest.raises(ValidationError):
        member.full_clean()


@pytest.mark.django_db
def test_member_requires_inactive_reason_when_inactive():
    """Inactive members should include the reason for inactivation."""
    member = Member(name="Maria Silva", is_active=False)

    with pytest.raises(ValidationError) as exc_info:
        member.full_clean()

    assert "inactive_reason" in exc_info.value.message_dict


def test_member_initials_use_first_two_name_parts():
    """Member initials should provide a simple avatar fallback."""
    member = Member(name="Maria Silva Santos")

    assert member.initials == "MS"


@pytest.mark.django_db
def test_member_resizes_uploaded_photo_before_storage(settings, tmp_path):
    """Member photo uploads should be converted to bounded JPEG files."""
    settings.MEDIA_ROOT = tmp_path

    member = Member.objects.create(
        name="Maria Silva",
        photo=_image_upload(),
    )

    assert member.photo.name.endswith(".jpg")
    member.photo.open("rb")
    try:
        with Image.open(member.photo.file) as stored_image:
            assert stored_image.format == "JPEG"
            assert max(stored_image.size) <= 512
    finally:
        member.photo.close()


@pytest.mark.django_db
def test_member_address_belongs_to_member():
    """Address should be linked to a single member."""
    member = Member.objects.create(name="Ailton Quaresma Trindade Junior")
    address = Address.objects.create(
        member=member,
        postal_code="04166003",
        state="SP",
        city="Sao Paulo",
        street="Avenida Padre Arlindo Vieira",
        street_number="3590",
        complement="Casa 02",
        district="Jardim Vergueiro",
    )

    assert address.member == member
    address.full_clean()
    assert str(address) == f"Address for {member.name}"


@pytest.mark.django_db
def test_contact_data_rejects_invalid_numeric_values():
    """Address and member phone numeric fields should reject malformed values."""
    member = Member(name="Maria Silva")
    address = Address(member=member, postal_code="01001-000", state="Sao Paulo")
    member_with_invalid_phone = Member(name="Joao Silva", phone="abc")

    with pytest.raises(ValidationError):
        address.full_clean()

    with pytest.raises(ValidationError):
        member_with_invalid_phone.full_clean()


@pytest.mark.django_db
def test_member_can_be_soft_deleted_restored_and_hard_deleted():
    """Member soft delete should hide records until they are restored."""
    member = Member.objects.create(name="Ailton Quaresma Trindade Junior")
    member_pk = member.pk

    deleted_count, deleted_by_model = member.delete()

    assert deleted_count == 1
    assert deleted_by_model == {"members.Member": 1}
    assert not Member.objects.filter(pk=member_pk).exists()

    deleted_member = Member.all_objects.get(pk=member_pk)
    assert deleted_member.deleted_at is not None

    restored_count, restored_by_model = deleted_member.restore()

    assert restored_count == 1
    assert restored_by_model == {"members.Member": 1}
    assert Member.objects.filter(pk=member_pk).exists()

    restored_member = Member.objects.get(pk=member_pk)
    restored_member.hard_delete()

    assert not Member.all_objects.filter(pk=member_pk).exists()


def test_member_fields_expose_help_texts():
    """Important member fields should expose Portuguese helper texts."""
    assert Member._meta.get_field("name").help_text == "Nome completo do membro."
    assert (
        Member._meta.get_field("is_church_member").help_text
        == "Indica se a pessoa é membro da igreja."
    )
    assert (
        Member._meta.get_field("cpf").help_text
        == "CPF do membro com 11 dígitos, sem pontos ou traço."
    )
    assert (
        Member._meta.get_field("marriage_date").help_text
        == "Data do casamento, quando houver."
    )
    assert (
        Member._meta.get_field("include_in_birthday_list").help_text
        == "Indica se o membro deve aparecer na lista de aniversariantes."
    )
    assert (
        Member._meta.get_field("baptism_date").help_text
        == "Data do batismo do membro."
    )
    assert (
        Member._meta.get_field("acclamation_date").help_text
        == "Data da aclamação do membro."
    )
    assert (
        Member._meta.get_field("inactive_reason").help_text
        == "Motivo informado quando o cadastro do membro está inativo."
    )
    assert (
        Member._meta.get_field("photo").help_text
        == "Foto do membro para identificação visual no sistema."
    )
    assert Member._meta.get_field("profession").help_text == "Profissão do membro."
    assert (
        Member._meta.get_field("phone").help_text
        == "Telefone do membro com DDD e somente dígitos."
    )
    assert (
        Member._meta.get_field("registration_type").help_text
        == "Tipo de cadastro do membro na igreja."
    )
    assert (
        Member._meta.get_field("classifications").help_text
        == "Classificações ministeriais vinculadas ao membro."
    )
