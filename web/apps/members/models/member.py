"""Member model for the members app."""

from io import BytesIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from PIL import Image, ImageOps

from .base import SoftDeleteManager, SoftDeleteModel, SoftDeleteQuerySet


MEMBER_PHOTO_MAX_DIMENSION = 512
MEMBER_PHOTO_JPEG_QUALITY = 85
CHRISTMAS_REGISTRATION_TYPE = "natal_feliz"


def _jpeg_photo_name(name):
    """Return a stable JPEG filename for a member photo upload."""
    if not name:
        return "member_photo.jpg"

    return str(Path(name).with_suffix(".jpg"))


def _to_rgb_image(image):
    """Return an RGB image, preserving transparent uploads on white background."""
    if image.mode == "RGB":
        return image

    if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.getchannel("A"))
        return background

    return image.convert("RGB")


def _resize_member_photo(uploaded_file, name):
    """Return a compressed JPEG ContentFile for a newly uploaded member photo."""
    uploaded_file.seek(0)
    with Image.open(uploaded_file) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail(
            (MEMBER_PHOTO_MAX_DIMENSION, MEMBER_PHOTO_MAX_DIMENSION),
            Image.Resampling.LANCZOS,
        )
        image = _to_rgb_image(image)

        output = BytesIO()
        image.save(
            output,
            format="JPEG",
            quality=MEMBER_PHOTO_JPEG_QUALITY,
            optimize=True,
        )

    uploaded_file.seek(0)
    return ContentFile(output.getvalue(), name=_jpeg_photo_name(name))


class MemberQuerySet(SoftDeleteQuerySet):
    """Provide the supported scopes for member and Natal Feliz records."""

    def church_members(self):
        """Return people who are members of the church."""
        return self.filter(is_church_member=True)

    def christmas_registrations(self):
        """Return people registered exclusively for the Natal Feliz campaign."""
        return self.filter(registration_type=CHRISTMAS_REGISTRATION_TYPE)

    def eligible_christmas_sponsors(self):
        """Return active church members and active Natal Feliz registrations."""
        return self.filter(is_active=True).filter(
            Q(is_church_member=True)
            | Q(registration_type=CHRISTMAS_REGISTRATION_TYPE)
        )


class MemberManager(SoftDeleteManager.from_queryset(MemberQuerySet)):
    """Hide removed records while exposing member-specific query scopes."""


class Member(SoftDeleteModel):
    """Store registration data for a church member or campaign participant."""

    class RegistrationType(models.TextChoices):
        """Allowed registration type values for member records."""

        LEADERSHIP = "lideranca", "Liderança"
        PASTOR = "pastor", "Pastor"
        MEMBER = "membro", "Membro"
        CHRISTMAS = CHRISTMAS_REGISTRATION_TYPE, "Cadastro Natal Feliz"

    class Classification(models.TextChoices):
        """Allowed service and ministry classification values for members."""

        CELEBRANDO = "celebrando", "Celebrando"
        SOUND_AND_MEDIA = "som_imagem", "Som e imagem"
        THEATER = "teatro", "Teatro"
        COMUNAKIDS = "comunakids", "ComunaKids"
        YOUTH = "jovens", "Jovens"
        WOMEN = "mulheres", "Mulheres"
        WORSHIP = "louvor", "Louvor"
        PASTORAL = "pastoral", "Pastoral"
        VOLUNTEER = "voluntario", "Voluntário"

    class Sex(models.TextChoices):
        """Allowed biological sex values for member records."""

        MALE = "male", "Masculino"
        FEMALE = "female", "Feminino"

    class MaritalStatus(models.TextChoices):
        """Allowed marital status values for member records."""

        SINGLE = "single", "Solteiro(a)"
        MARRIED = "married", "Casado(a)"
        STABLE_UNION = "stable_union", "União estável"
        DIVORCED = "divorced", "Divorciado(a)"
        WIDOWED = "widowed", "Viúvo(a)"

    name = models.CharField(max_length=255, help_text="Nome completo do membro.")
    is_church_member = models.BooleanField(
        default=True,
        help_text="Indica se a pessoa é membro da igreja.",
    )
    photo = models.ImageField(
        upload_to="members/%Y/%m/",
        blank=True,
        null=True,
        help_text="Foto do membro para identificação visual no sistema.",
    )
    registration_type = models.CharField(
        max_length=20,
        choices=RegistrationType.choices,
        default=RegistrationType.MEMBER,
        help_text="Tipo de cadastro do membro na igreja.",
    )
    classifications = models.JSONField(
        blank=True,
        default=list,
        help_text="Classificações ministeriais vinculadas ao membro.",
    )
    cpf = models.CharField(
        max_length=11,
        blank=True,
        null=True,
        unique=True,
        validators=[RegexValidator(r"^\d{11}$", "Informe um CPF com 11 dígitos.")],
        help_text="CPF do membro com 11 dígitos, sem pontos ou traço.",
    )
    birth_date = models.DateField(
        blank=True,
        null=True,
        help_text="Data de nascimento do membro.",
    )
    baptism_date = models.DateField(
        blank=True,
        null=True,
        help_text="Data do batismo do membro.",
    )
    acclamation_date = models.DateField(
        blank=True,
        null=True,
        help_text="Data da aclamação do membro.",
    )
    include_in_birthday_list = models.BooleanField(
        default=True,
        help_text="Indica se o membro deve aparecer na lista de aniversariantes.",
    )
    sex = models.CharField(
        max_length=6,
        blank=True,
        choices=Sex.choices,
        help_text="Sexo informado no cadastro.",
    )
    birthplace = models.CharField(
        max_length=255,
        blank=True,
        help_text="Cidade de nascimento ou naturalidade do membro.",
    )
    profession = models.CharField(
        max_length=255,
        blank=True,
        help_text="Profissão do membro.",
    )
    email = models.EmailField(
        blank=True,
        help_text="Endereço de e-mail principal do membro.",
    )
    phone = models.CharField(
        max_length=15,
        blank=True,
        validators=[
            RegexValidator(r"^\d{8,15}$", "Informe somente dígitos no telefone.")
        ],
        help_text="Telefone do membro com DDD e somente dígitos.",
    )
    referred_by = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Nome da pessoa que indicou o participante para a campanha.",
    )
    father_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Nome do pai do membro.",
    )
    mother_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Nome da mãe do membro.",
    )
    spouse_name = models.CharField(
        max_length=255,
        blank=True,
        help_text="Nome do cônjuge, quando houver.",
    )
    marital_status = models.CharField(
        max_length=20,
        blank=True,
        choices=MaritalStatus.choices,
        help_text="Estado civil do membro.",
    )
    marriage_date = models.DateField(
        blank=True,
        null=True,
        help_text="Data do casamento, quando houver.",
    )
    is_active = models.BooleanField(
        default=True,
        help_text="Indica se o cadastro do membro está ativo no sistema.",
    )
    inactive_reason = models.TextField(
        blank=True,
        help_text="Motivo informado quando o cadastro do membro está inativo.",
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="Data e hora em que o cadastro foi criado.",
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        help_text="Data e hora da última atualização do cadastro.",
    )

    objects = MemberManager()
    all_objects = MemberQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        registration_type=CHRISTMAS_REGISTRATION_TYPE,
                        is_church_member=False,
                    )
                    | (
                        ~Q(registration_type=CHRISTMAS_REGISTRATION_TYPE)
                        & Q(is_church_member=True)
                    )
                ),
                name="member_registration_matches_membership",
            )
        ]

    def __str__(self):
        """Return the member name for admin and shell displays."""
        return self.name

    def save(self, *args, **kwargs):
        """Synchronize membership status and resize newly uploaded photos."""
        self._sync_membership_status()

        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = set(update_fields)
            update_fields.add("is_church_member")
            if self.registration_type == self.RegistrationType.CHRISTMAS:
                update_fields.add("include_in_birthday_list")
            kwargs["update_fields"] = list(update_fields)

        if self.photo and not getattr(self.photo, "_committed", True):
            self.photo = _resize_member_photo(self.photo.file, self.photo.name)

        super().save(*args, **kwargs)

    @property
    def initials(self):
        """Return up to two initials for avatar fallback displays."""
        name_parts = [part for part in self.name.split() if part]
        if not name_parts:
            return "?"

        return "".join(part[0].upper() for part in name_parts[:2])

    def get_classifications_display(self):
        """Return selected classifications as a comma-separated display string."""
        labels_by_value = dict(self.Classification.choices)
        labels = [
            labels_by_value[value]
            for value in self.classifications
            if value in labels_by_value
        ]
        return ", ".join(labels)

    def clean(self):
        """Validate inactive reason and selected classifications."""
        super().clean()
        self._sync_membership_status()

        inactive_reason = str(getattr(self, "inactive_reason", "") or "").strip()
        if not self.is_active and not inactive_reason:
            raise ValidationError(
                {"inactive_reason": "Informe o motivo para inativar o cadastro."}
            )

        classifications = self.classifications or []
        valid_classifications = {value for value, _label in self.Classification.choices}
        if not isinstance(classifications, list) or any(
            value not in valid_classifications for value in classifications
        ):
            raise ValidationError(
                {"classifications": "Selecione apenas classificações válidas."}
            )

    def _sync_membership_status(self):
        """Derive church membership flags from the registration type."""
        is_christmas_registration = (
            self.registration_type == self.RegistrationType.CHRISTMAS
        )
        self.is_church_member = not is_christmas_registration
        if is_christmas_registration:
            self.include_in_birthday_list = False
