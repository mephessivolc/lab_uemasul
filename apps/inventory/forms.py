from django import forms
from django.conf import settings
from django.core.files.uploadedfile import UploadedFile

from apps.core.forms import BootstrapFormMixin
from apps.organization.models import Laboratory

from .models import Equipment, EquipmentCategory, MovementKind, UnitOfMeasure
from .services import EDITABLE_FIELDS, MANUAL_KINDS

DECISIONS = [("approve", "Aprovar"), ("reject", "Recusar")]


class EquipmentForm(BootstrapFormMixin, forms.ModelForm):
    justification = forms.CharField(
        label="Justificativa (para a aprovação do professor)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    class Meta:
        model = Equipment
        fields = (*EDITABLE_FIELDS, "photo")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "kit_contents": forms.Textarea(attrs={"rows": 3}),
            "patrimony": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, pending=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = EquipmentCategory.objects.active()
        self.fields["unit"].queryset = UnitOfMeasure.objects.active()
        if not pending:
            del self.fields["justification"]

    def clean_photo(self):
        """Só imagens comuns e pequenas (o conteúdo já é conferido pelo Pillow)."""
        photo = self.cleaned_data.get("photo")
        if not isinstance(photo, UploadedFile):
            return photo  # sem foto nova: mantém a atual
        extension = (photo.name or "").rsplit(".", 1)[-1].lower()
        if extension not in settings.UPLOAD_IMAGE_EXTENSIONS:
            allowed = ", ".join(settings.UPLOAD_IMAGE_EXTENSIONS)
            raise forms.ValidationError(f"Formato não aceito. Use: {allowed}.")
        if photo.size > settings.UPLOAD_IMAGE_MAX_MB * 1024 * 1024:
            raise forms.ValidationError(
                f"A foto passa de {settings.UPLOAD_IMAGE_MAX_MB} MB. Envie uma imagem menor."
            )
        return photo

    def _post_clean(self):
        # A validação do modelo (código único, unidade x categoria) é feita no
        # serviço, que também atende às alterações pendentes.
        pass

    def payload(self):
        return {field: self.cleaned_data.get(field) for field in EDITABLE_FIELDS}


class EquipmentCreateForm(EquipmentForm):
    laboratory = forms.ModelChoiceField(label="Laboratório", queryset=Laboratory.objects.none())
    initial_quantity = forms.DecimalField(
        label="Quantidade inicial", min_value=0, required=False, decimal_places=3
    )

    field_order = ["laboratory", "code", "name", "category", "unit", "initial_quantity"]

    def __init__(self, *args, laboratories=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["laboratory"].queryset = Laboratory.objects.filter(
            pk__in=[lab.pk for lab in laboratories]
        )
        self.order_fields(self.field_order)


class StockForm(BootstrapFormMixin, forms.Form):
    kind = forms.ChoiceField(label="Movimentação")
    quantity = forms.DecimalField(label="Quantidade", min_value=0, decimal_places=3)
    note = forms.CharField(
        label="Observação",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Obrigatória para ajustes.",
    )

    def __init__(self, *args, equipment, **kwargs):
        super().__init__(*args, **kwargs)
        kinds = dict(MANUAL_KINDS)
        if not equipment.is_kit:
            kinds.pop(MovementKind.KIT_RESTORED)
        self.fields["kind"].choices = list(kinds.items())


class WriteOffForm(BootstrapFormMixin, forms.Form):
    quantity = forms.DecimalField(label="Quantidade danificada a baixar", min_value=0)
    note = forms.CharField(label="Motivo", widget=forms.Textarea(attrs={"rows": 2}))


class DecisionForm(BootstrapFormMixin, forms.Form):
    decision = forms.ChoiceField(label="Decisão", choices=DECISIONS)
    reason = forms.CharField(
        label="Motivo",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Obrigatório para recusar.",
    )


class TransferRequestForm(BootstrapFormMixin, forms.Form):
    destination = forms.ModelChoiceField(
        label="Laboratório de destino (o seu)", queryset=Laboratory.objects.none()
    )
    target = forms.ModelChoiceField(
        label="Somar a um equipamento já cadastrado no destino",
        queryset=Equipment.objects.none(),
        required=False,
        empty_label="Não — criar um novo cadastro no destino",
    )
    quantity = forms.DecimalField(label="Quantidade", min_value=0, decimal_places=3)
    justification = forms.CharField(label="Justificativa", widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, source, destinations, **kwargs):
        super().__init__(*args, **kwargs)
        ids = [lab.pk for lab in destinations]
        self.fields["destination"].queryset = Laboratory.objects.filter(pk__in=ids)
        self.fields["target"].queryset = (
            Equipment.objects.active()
            .filter(
                laboratory_id__in=ids,
                unit=source.unit,
                category__behavior=source.category.behavior,
            )
            .select_related("laboratory")
        )
        self.fields["target"].label_from_instance = lambda e: f"{e.laboratory} — {e}"


class TransferDecisionForm(DecisionForm):
    approved_quantity = forms.DecimalField(
        label="Quantidade aprovada",
        required=False,
        min_value=0,
        decimal_places=3,
        help_text="Deixe vazio para aprovar a quantidade solicitada.",
    )


class ImportForm(BootstrapFormMixin, forms.Form):
    laboratory = forms.ModelChoiceField(label="Laboratório", queryset=Laboratory.objects.none())
    file = forms.FileField(label="Planilha (.xlsx ou .csv)")

    def __init__(self, *args, laboratories=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["laboratory"].queryset = Laboratory.objects.filter(
            pk__in=[lab.pk for lab in laboratories]
        )
