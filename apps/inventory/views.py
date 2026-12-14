import csv
import hashlib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.generic import DetailView, FormView, ListView, TemplateView

from apps.core.ratelimit import rate_limit
from apps.core.text import normalize_search
from apps.organization.models import Laboratory
from apps.organization.policies import is_system_admin

from . import importing, policies, services
from .forms import (
    DecisionForm,
    EquipmentCreateForm,
    EquipmentForm,
    ImportForm,
    StockForm,
    TransferDecisionForm,
    TransferRequestForm,
    WriteOffForm,
)
from .models import (
    EMPTY_BALANCES,
    Behavior,
    Equipment,
    EquipmentCategory,
    EquipmentChangeRequest,
    RequestStatus,
    TransferRequest,
    balances_for,
)


def _service_errors(form, error):
    if hasattr(error, "error_dict"):
        for field, msgs in error.message_dict.items():
            for msg in msgs:
                form.add_error(field if field in form.fields else None, msg)
    else:
        for msg in error.messages:
            form.add_error(None, msg)


# ---------------------------------------------------------------------------
# Consulta
# ---------------------------------------------------------------------------
class EquipmentListView(ListView):
    """Lista pública: nome, laboratório, categoria e disponibilidade (seção 7.6)."""

    template_name = "inventory/equipment_list.html"
    context_object_name = "equipment_list"
    paginate_by = 50

    def get_queryset(self):
        queryset = Equipment.objects.active().select_related(
            "laboratory__course__center", "category", "unit"
        )
        params = self.request.GET
        if params.get("lab"):
            queryset = queryset.filter(laboratory_id=params["lab"])
        if params.get("categoria"):
            queryset = queryset.filter(category_id=params["categoria"])
        search = params.get("q", "").strip()[:100]
        if search:
            # Sem acentos e sem diferenciar maiúsculas: "optica" encontra "Óptica".
            condition = Q(search_text__contains=normalize_search(search))
            if self.request.user.is_authenticated:
                condition |= Q(patrimony__icontains=search)
            queryset = queryset.filter(condition)
        return queryset.order_by("name")

    def get(self, request, *args, **kwargs):
        """Visitantes sem login recebem a lista do cache por alguns segundos:
        atualizações seguidas não chegam a consultar o banco."""
        seconds = settings.PUBLIC_LIST_CACHE_SECONDS
        cacheable = (
            seconds
            and not request.user.is_authenticated
            and "messages" not in request.COOKIES
            and not request.session.get("_messages")
        )
        if not cacheable:
            return super().get(request, *args, **kwargs)
        key = "public_list:" + hashlib.sha256(request.get_full_path().encode()).hexdigest()
        content = cache.get(key)
        if content is not None:
            return HttpResponse(content)
        response = super().get(request, *args, **kwargs)
        response.render()
        if response.status_code == 200:
            cache.set(key, response.content, seconds)
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        page = context["equipment_list"]
        balances = balances_for(item.pk for item in page)
        user = self.request.user
        visible_location = set()
        if user.is_authenticated:
            labs = {item.laboratory for item in page}
            visible_location = {lab.pk for lab in labs if policies.can_view_location(user, lab)}
        rows = []
        for item in page:
            balance = balances.get(item.pk, EMPTY_BALANCES)
            below = (
                item.min_stock is not None
                and item.category.behavior == Behavior.CONSUMABLE
                and balance["available"] <= item.min_stock
            )
            rows.append(
                {
                    "item": item,
                    "balance": balance,
                    "show_location": item.laboratory_id in visible_location,
                    "below_min": below and item.laboratory_id in visible_location,
                }
            )
        context.update(
            rows=rows,
            laboratories=Laboratory.objects.active().select_related("course"),
            categories=EquipmentCategory.objects.active(),
            can_create=bool(policies.managed_laboratories(user)),
            can_import=any(
                policies.can_import(user, lab) for lab in policies.managed_laboratories(user)
            ),
        )
        return context


class EquipmentDetailView(LoginRequiredMixin, DetailView):
    template_name = "inventory/equipment_detail.html"
    context_object_name = "equipment"

    def get_queryset(self):
        queryset = Equipment.objects.select_related(
            "laboratory__course__center", "category", "unit"
        )
        if is_system_admin(self.request.user):
            return queryset
        return queryset.filter(is_active=True)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user, equipment = self.request.user, self.object
        lab = equipment.laboratory
        can_records = policies.can_view_records(user, lab)
        context.update(
            balances=equipment.balances(),
            show_location=policies.can_view_location(user, lab),
            can_records=can_records,
            can_manage=policies.can_manage_equipment(user, lab),
            can_deactivate=policies.can_deactivate(user, lab),
            can_transfer=any(
                lab.pk != other.pk and lab.course.center_id == other.course.center_id
                for other in policies.professor_laboratories(user)
            ),
            movements=equipment.movements.select_related("created_by")[:50] if can_records else [],
            pending=equipment.change_requests.filter(status=RequestStatus.PENDING)
            if can_records
            else [],
        )
        return context


# ---------------------------------------------------------------------------
# Cadastro, edição e movimentação
# ---------------------------------------------------------------------------
class EquipmentCreateView(LoginRequiredMixin, FormView):
    template_name = "inventory/equipment_form.html"
    form_class = EquipmentCreateForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.labs = policies.managed_laboratories(request.user)
            if not self.labs:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        pending = not any(policies.applies_directly(self.request.user, lab) for lab in self.labs)
        return {**super().get_form_kwargs(), "laboratories": self.labs, "pending": pending}

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            obj, pending = services.create_equipment(
                self.request.user,
                data["laboratory"],
                form.payload(),
                initial_quantity=data.get("initial_quantity") or None,
                photo=data.get("photo"),
                justification=data.get("justification", ""),
            )
        except ValidationError as error:
            _service_errors(form, error)
            return self.form_invalid(form)
        if pending:
            messages.info(self.request, "Cadastro enviado para aprovação do professor responsável.")
            return redirect("inventory:pending_changes")
        messages.success(self.request, f"{obj.name} cadastrado.")
        return redirect("inventory:detail", pk=obj.pk)


class _EquipmentActionMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        self.equipment = get_object_or_404(
            Equipment.objects.select_related("laboratory__course__center", "unit", "category"),
            pk=kwargs["pk"],
            is_active=True,
        )
        if request.user.is_authenticated and not self.allowed(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def allowed(self, user):
        return policies.can_manage_equipment(user, self.equipment.laboratory)

    @property
    def is_direct(self):
        return policies.applies_directly(self.request.user, self.equipment.laboratory)

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "equipment": self.equipment}

    def done(self, pending, text):
        if pending:
            messages.info(self.request, "Enviado para aprovação do professor responsável.")
        else:
            messages.success(self.request, text)
        return redirect("inventory:detail", pk=self.equipment.pk)


class EquipmentUpdateView(_EquipmentActionMixin, FormView):
    template_name = "inventory/equipment_form.html"
    form_class = EquipmentForm

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "instance": self.equipment,
            "pending": not self.is_direct,
        }

    def form_valid(self, form):
        try:
            _, pending = services.update_equipment(
                self.request.user,
                self.equipment,
                form.payload(),
                photo=form.cleaned_data.get("photo") if "photo" in form.changed_data else None,
                justification=form.cleaned_data.get("justification", ""),
            )
        except ValidationError as error:
            _service_errors(form, error)
            return self.form_invalid(form)
        return self.done(pending, "Dados atualizados.")


class StockMovementView(_EquipmentActionMixin, FormView):
    template_name = "inventory/stock_form.html"
    form_class = StockForm

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "equipment": self.equipment}

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            _, pending = services.change_stock(
                self.request.user, self.equipment, data["kind"], data["quantity"], note=data["note"]
            )
        except ValidationError as error:
            _service_errors(form, error)
            return self.form_invalid(form)
        return self.done(pending, "Movimentação registrada.")


class WriteOffView(_EquipmentActionMixin, FormView):
    template_name = "inventory/write_off_form.html"
    form_class = WriteOffForm

    def allowed(self, user):
        return policies.can_deactivate(user, self.equipment.laboratory)

    def get_context_data(self, **kwargs):
        return {**super().get_context_data(**kwargs), "balances": self.equipment.balances()}

    def form_valid(self, form):
        try:
            services.write_off(
                self.request.user,
                self.equipment,
                form.cleaned_data["quantity"],
                note=form.cleaned_data["note"],
            )
        except ValidationError as error:
            _service_errors(form, error)
            return self.form_invalid(form)
        return self.done(False, "Baixa definitiva registrada.")


class EquipmentDeactivateView(_EquipmentActionMixin, View):
    http_method_names = ["post"]

    def allowed(self, user):
        return policies.can_deactivate(user, self.equipment.laboratory)

    def post(self, request, pk):
        try:
            services.deactivate_equipment(request.user, self.equipment)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
            return redirect("inventory:detail", pk=pk)
        messages.success(request, f"{self.equipment.name} foi inativado.")
        return redirect("inventory:list")


# ---------------------------------------------------------------------------
# Alterações pendentes
# ---------------------------------------------------------------------------
class PendingChangesView(LoginRequiredMixin, TemplateView):
    template_name = "inventory/pending_changes.html"

    def get_context_data(self, **kwargs):
        user = self.request.user
        pending = EquipmentChangeRequest.objects.filter(
            status=RequestStatus.PENDING
        ).select_related("laboratory__course__center", "equipment", "requested_by")
        to_decide = [
            (change, services.describe_change(change))
            for change in pending
            if policies.can_decide_change(user, change)
        ]
        mine = EquipmentChangeRequest.objects.filter(requested_by=user).select_related(
            "laboratory", "equipment", "decided_by"
        )[:30]
        return {
            **super().get_context_data(**kwargs),
            "to_decide": to_decide,
            "mine": mine,
            "form": DecisionForm(),
        }


class DecideChangeView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        change = get_object_or_404(EquipmentChangeRequest, pk=pk)
        form = DecisionForm(request.POST)
        if form.is_valid():
            try:
                services.decide_change(
                    request.user,
                    change,
                    approve=form.cleaned_data["decision"] == "approve",
                    reason=form.cleaned_data["reason"],
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, "Decisão registrada.")
        return redirect("inventory:pending_changes")


# ---------------------------------------------------------------------------
# Transferências
# ---------------------------------------------------------------------------
class TransferListView(LoginRequiredMixin, TemplateView):
    template_name = "inventory/transfer_list.html"

    def get_context_data(self, **kwargs):
        user = self.request.user
        base = TransferRequest.objects.select_related(
            "source_equipment__laboratory",
            "source_equipment__unit",
            "destination_laboratory",
            "requested_by",
            "decided_by",
        )
        pending = base.filter(status=RequestStatus.PENDING)
        return {
            **super().get_context_data(**kwargs),
            "to_decide": [t for t in pending if policies.can_decide_transfer(user, t)],
            "mine": base.filter(requested_by=user)[:30],
            "form": TransferDecisionForm(),
        }


class TransferRequestView(LoginRequiredMixin, FormView):
    template_name = "inventory/transfer_form.html"
    form_class = TransferRequestForm

    def dispatch(self, request, *args, **kwargs):
        self.source = get_object_or_404(
            Equipment.objects.select_related("laboratory__course", "unit", "category"),
            pk=kwargs["pk"],
            is_active=True,
        )
        if request.user.is_authenticated:
            center = self.source.laboratory.course.center_id
            self.destinations = [
                lab
                for lab in policies.professor_laboratories(request.user)
                if lab.pk != self.source.laboratory_id and lab.course.center_id == center
            ]
            if not self.destinations:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {
            **super().get_form_kwargs(),
            "source": self.source,
            "destinations": self.destinations,
        }

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "equipment": self.source,
            "balances": self.source.balances(),
        }

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            services.request_transfer(
                self.request.user,
                self.source,
                data["destination"],
                data["quantity"],
                justification=data["justification"],
                target=data.get("target"),
            )
        except ValidationError as error:
            _service_errors(form, error)
            return self.form_invalid(form)
        messages.success(
            self.request, "Transferência requisitada ao professor do laboratório de origem."
        )
        return redirect("inventory:transfers")


class DecideTransferView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        transfer = get_object_or_404(TransferRequest, pk=pk)
        form = TransferDecisionForm(request.POST)
        if form.is_valid():
            try:
                services.decide_transfer(
                    request.user,
                    transfer,
                    approve=form.cleaned_data["decision"] == "approve",
                    approved_quantity=form.cleaned_data.get("approved_quantity"),
                    reason=form.cleaned_data["reason"],
                )
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            else:
                messages.success(request, "Decisão registrada.")
        return redirect("inventory:transfers")


# ---------------------------------------------------------------------------
# Importação por planilha
# ---------------------------------------------------------------------------
IMPORT_SESSION_KEY = "inventory_import"


@method_decorator(rate_limit("import", limit=10, window=3600), name="dispatch")
class ImportView(LoginRequiredMixin, FormView):
    template_name = "inventory/import_form.html"
    form_class = ImportForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.labs = [
                lab
                for lab in Laboratory.objects.active().select_related("course")
                if policies.can_import(request.user, lab)
            ]
            if not self.labs:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "laboratories": self.labs}

    def form_valid(self, form):
        lab = form.cleaned_data["laboratory"]
        try:
            rows = importing.read_rows(form.cleaned_data["file"])
        except ValidationError as error:
            _service_errors(form, error)
            return self.form_invalid(form)
        clean, errors = importing.validate_rows(rows)
        if not errors:
            self.request.session[IMPORT_SESSION_KEY] = {
                "laboratory": lab.pk,
                "rows": importing.to_session(clean),
            }
        return render(
            self.request,
            "inventory/import_preview.html",
            {"laboratory": lab, "rows": clean, "errors": errors},
        )


class ImportConfirmView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request):
        data = request.session.pop(IMPORT_SESSION_KEY, None)
        if not data:
            messages.error(
                request, "Nenhuma importação para confirmar. Envie a planilha novamente."
            )
            return redirect("inventory:import")
        lab = get_object_or_404(Laboratory, pk=data["laboratory"])
        try:
            created = services.import_equipment(
                request.user, lab, importing.from_session(data["rows"])
            )
        except ValidationError as error:
            messages.error(request, "Importação cancelada: " + " ".join(error.messages))
            return redirect("inventory:import")
        messages.success(request, f"{len(created)} equipamento(s) importado(s) em {lab}.")
        return redirect(f"{reverse('inventory:list')}?lab={lab.pk}")


def import_template(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="modelo_inventario.csv"'
    response.write("\ufeff")  # BOM: o Excel abre com acentos corretos
    writer = csv.writer(response, delimiter=";")
    writer.writerow(importing.TEMPLATE_HEADER)
    writer.writerow(importing.TEMPLATE_EXAMPLE)
    return response
