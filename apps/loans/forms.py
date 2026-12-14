from datetime import timedelta

from django import forms
from django.conf import settings
from django.utils import timezone

from apps.core.forms import BootstrapFormMixin, apply_bootstrap_classes

from .models import UsageType


class RequestForm(BootstrapFormMixin, forms.Form):
    usage_type = forms.ChoiceField(label="Tipo de uso", choices=UsageType.choices)
    purpose = forms.CharField(
        label="Finalidade",
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Ex.: aula prática de Física Experimental I, projeto de pesquisa.",
    )
    due_date = forms.DateField(
        label="Data de devolução",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    longer_period_note = forms.CharField(
        label="Precisa de mais tempo?",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text=(
            f"O prazo máximo é de {settings.LOAN_MAX_DAYS} dias. Se precisar de mais, explique; "
            "o professor pode ampliar na aprovação."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["due_date"].initial = today + timedelta(days=7)
        self.fields["due_date"].widget.attrs.update(
            min=today.isoformat(),
            max=(today + timedelta(days=settings.LOAN_MAX_DAYS)).isoformat(),
        )


class ReasonForm(BootstrapFormMixin, forms.Form):
    reason = forms.CharField(label="Motivo", widget=forms.Textarea(attrs={"rows": 2}))


class OptionalReasonForm(BootstrapFormMixin, forms.Form):
    reason = forms.CharField(label="Motivo (opcional)", required=False)


class ApproveForm(BootstrapFormMixin, forms.Form):
    due_date = forms.DateField(
        label="Data de devolução", widget=forms.DateInput(attrs={"type": "date"})
    )
    justification = forms.CharField(
        label="Justificativa",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Obrigatória se reduzir quantidades ou mudar a data (vai para o requerente).",
    )

    def __init__(self, *args, lab_loan, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["due_date"].initial = lab_loan.due_date
        self.item_fields = []
        for item in lab_loan.items.select_related("equipment__unit"):
            name = f"qty_{item.pk}"
            self.fields[name] = forms.DecimalField(
                label=f"{item.equipment.name} ({item.equipment.unit.symbol})",
                initial=item.requested_quantity.normalize(),
                min_value=0,
                max_value=item.requested_quantity,
                decimal_places=3,
            )
            self.item_fields.append((item, name))
        apply_bootstrap_classes(self.fields)

    def quantities(self):
        return {item.pk: self.cleaned_data[name] for item, name in self.item_fields}


class SeparateForm(BootstrapFormMixin, forms.Form):
    confirm_registration = forms.BooleanField(
        label="Conferi os dados do requerente e confirmo o cadastro", required=False
    )


class TermUploadForm(BootstrapFormMixin, forms.Form):
    file = forms.FileField(label="Termo assinado (PDF)")


class ReturnForm(BootstrapFormMixin, forms.Form):
    occurrence_description = forms.CharField(
        label="Descrição da ocorrência",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Obrigatória se houver dano, falta ou kit incompleto (gera bloqueio).",
    )

    def __init__(self, *args, lab_loan, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows = []
        items = lab_loan.items.select_related("equipment__unit", "equipment__category")
        for item in items:
            equipment = item.equipment
            if item.quantity <= 0 or equipment.is_consumable:
                continue
            names = {"damaged": f"damaged_{item.pk}", "missing": f"missing_{item.pk}"}
            self.fields[names["damaged"]] = forms.DecimalField(
                label="Danificados", min_value=0, initial=0, decimal_places=3
            )
            self.fields[names["missing"]] = forms.DecimalField(
                label="Não devolvidos", min_value=0, initial=0, decimal_places=3
            )
            if equipment.is_kit:
                names["incomplete"] = f"incomplete_{item.pk}"
                self.fields[names["incomplete"]] = forms.DecimalField(
                    label="Kits incompletos", min_value=0, initial=0, decimal_places=0
                )
            names["note"] = f"note_{item.pk}"
            self.fields[names["note"]] = forms.CharField(label="Observação", required=False)
            self.rows.append((item, names))
        self.order_fields(
            [*(n for _, names in self.rows for n in names.values()), "occurrence_description"]
        )
        apply_bootstrap_classes(self.fields)

    def row_fields(self):
        return [
            (item, {key: self[name] for key, name in names.items()}) for item, names in self.rows
        ]

    def results(self):
        return {
            item.pk: {key: self.cleaned_data.get(name) for key, name in names.items()}
            for item, names in self.rows
        }


class ReleaseForm(BootstrapFormMixin, forms.Form):
    memo = forms.CharField(
        label="Memorando explicativo",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Registre por que o bloqueio está sendo liberado.",
    )
