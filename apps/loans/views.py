from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import ListView, TemplateView

from apps.core.ratelimit import rate_limit
from apps.inventory.models import Equipment
from apps.organization.models import Laboratory
from apps.organization.policies import can_act_as_lab_assistant, can_act_as_lab_professor

from . import cart, policies, services, terms
from .forms import (
    ApproveForm,
    OptionalReasonForm,
    ReasonForm,
    ReleaseForm,
    RequestForm,
    ReturnForm,
    SeparateForm,
    TermUploadForm,
)
from .models import OPEN_STATUSES, LabLoan, LoanStatus, SignedTerm, UserBlock


def _errors(request, error):
    messages.error(request, " ".join(getattr(error, "messages", [str(error)])))


# ---------------------------------------------------------------------------
# Carrinho e requisição
# ---------------------------------------------------------------------------
@method_decorator(rate_limit("cart_add", limit=60, window=60), name="dispatch")
class CartAddView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        equipment = get_object_or_404(Equipment, pk=pk, is_active=True)
        try:
            cart.add(request, equipment, request.POST.get("quantity", "1"))
        except ValidationError as error:
            _errors(request, error)
        else:
            messages.success(request, f"{equipment.name} adicionado ao carrinho.")
        target = request.POST.get("next", "")
        if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
            return redirect(target)
        return redirect("loans:cart")


@method_decorator(rate_limit("request_submit", limit=20, window=60), name="dispatch")
class CartView(LoginRequiredMixin, TemplateView):
    template_name = "loans/cart.html"

    def get_context_data(self, form=None, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "groups": cart.lines(self.request),
            "form": form or RequestForm(),
            "blocked": policies.is_blocked(self.request.user),
        }

    def post(self, request):
        action = request.POST.get("action")
        if action == "update":
            for key, value in request.POST.items():
                if key.startswith("qty_"):
                    equipment = get_object_or_404(Equipment, pk=key[4:])
                    try:
                        cart.set_quantity(request, equipment, value or "0")
                    except ValidationError as error:
                        _errors(request, error)
            return redirect("loans:cart")
        if action and action.startswith("remove_"):
            cart.remove(request, action[7:])
            return redirect("loans:cart")

        form = RequestForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        try:
            loan_request = services.create_request(
                request.user,
                items=cart.items_for_request(request),
                **form.cleaned_data,
            )
        except (ValidationError, PermissionDenied) as error:
            _errors(request, error)
            return self.render_to_response(self.get_context_data(form=form))
        cart.clear(request)
        count = loan_request.lab_loans.count()
        messages.success(
            request,
            f"Requisição enviada ({count} pedido(s), um por laboratório). "
            "Você receberá o resultado por e-mail.",
        )
        return redirect("loans:my_loans")


class MyLoansView(LoginRequiredMixin, ListView):
    template_name = "loans/my_loans.html"
    context_object_name = "loans"
    paginate_by = 25

    def get_queryset(self):
        return (
            LabLoan.objects.filter(request__requester=self.request.user)
            .select_related("laboratory", "request")
            .prefetch_related("items__equipment__unit")
        )

    def get_context_data(self, **kwargs):
        blocks = UserBlock.objects.active().filter(user=self.request.user)
        return {
            **super().get_context_data(**kwargs),
            "blocks": blocks,
            "blocked": policies.is_blocked(self.request.user),
        }


# ---------------------------------------------------------------------------
# Fila do laboratório
# ---------------------------------------------------------------------------
QUEUE_FILTERS = {
    "abertos": ("Em andamento", OPEN_STATUSES),
    "emprestados": ("Emprestados", (LoanStatus.CHECKED_OUT,)),
    "encerrados": (
        "Encerrados",
        (LoanStatus.RETURNED, LoanStatus.REJECTED, LoanStatus.EXPIRED, LoanStatus.CANCELED),
    ),
}


class LabQueueView(LoginRequiredMixin, ListView):
    template_name = "loans/lab_queue.html"
    context_object_name = "loans"
    paginate_by = 50

    def get_labs(self):
        labs = Laboratory.objects.active().select_related("course__center")
        user = self.request.user
        return [
            lab
            for lab in labs
            if can_act_as_lab_assistant(user, lab)
            or can_act_as_lab_professor(user, lab, intervention_open=True)
        ]

    def get_queryset(self):
        self.labs = self.get_labs()
        if not self.labs:
            raise PermissionDenied
        self.current = self.request.GET.get("filtro", "abertos")
        statuses = QUEUE_FILTERS.get(self.current, QUEUE_FILTERS["abertos"])[1]
        queryset = LabLoan.objects.filter(
            laboratory__in=self.labs, status__in=statuses
        ).select_related("laboratory", "request__requester")
        if self.request.GET.get("lab"):
            queryset = queryset.filter(laboratory_id=self.request.GET["lab"])
        return queryset.order_by(
            "due_date" if self.current == "emprestados" else "stage_started_at"
        )

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "labs": self.labs,
            "filters": {key: label for key, (label, _) in QUEUE_FILTERS.items()},
            "current": self.current,
        }


# ---------------------------------------------------------------------------
# Detalhe do pedido e ações
# ---------------------------------------------------------------------------
class LabLoanDetailView(LoginRequiredMixin, TemplateView):
    template_name = "loans/lab_loan_detail.html"

    def get_context_data(self, **kwargs):
        lab_loan = get_object_or_404(
            LabLoan.objects.select_related("laboratory__course__center", "request__requester"),
            pk=kwargs["pk"],
        )
        user = self.request.user
        if not policies.can_view(user, lab_loan):
            raise PermissionDenied
        status = lab_loan.status
        operate = policies.can_operate(user, lab_loan)
        approve = policies.can_approve(user, lab_loan)
        context = {
            "lab_loan": lab_loan,
            "loan_request": lab_loan.request,
            "items": lab_loan.items.select_related("equipment__unit", "equipment__category"),
            "transitions": lab_loan.transitions.select_related("actor"),
            "signed_terms": lab_loan.signed_terms.select_related("uploaded_by"),
            "occurrences": lab_loan.occurrences.select_related("registered_by"),
            "is_requester": lab_loan.request.requester_id == user.pk,
            "can_verify": status == LoanStatus.REQUESTED and operate,
            "can_approve": status == LoanStatus.VERIFIED and approve,
            "can_reject": policies.can_reject(user, lab_loan),
            "can_separate": status == LoanStatus.APPROVED and operate,
            "can_checkout": status == LoanStatus.READY_FOR_PICKUP and operate,
            "can_return": status == LoanStatus.CHECKED_OUT and operate,
            "can_withdraw": policies.can_withdraw(user, lab_loan),
            "can_upload_term": policies.can_upload_term(user, lab_loan),
            "can_view_term": policies.can_view_term(user, lab_loan),
            "has_term": bool(lab_loan.term_code),
            "reject_form": ReasonForm(),
            "withdraw_form": OptionalReasonForm(),
            "separate_form": SeparateForm(),
            "term_form": TermUploadForm(),
        }
        if context["can_approve"]:
            context["approve_form"] = ApproveForm(lab_loan=lab_loan)
        if context["can_return"]:
            context["return_form"] = ReturnForm(lab_loan=lab_loan)
        return {**super().get_context_data(**kwargs), **context}


class _LoanActionView(LoginRequiredMixin, View):
    http_method_names = ["post"]
    success_message = "Registrado."

    def post(self, request, pk):
        lab_loan = get_object_or_404(LabLoan, pk=pk)
        try:
            self.perform(request, lab_loan)
        except (ValidationError, PermissionDenied) as error:
            _errors(request, error)
        else:
            messages.success(request, self.success_message)
        return redirect("loans:detail", pk=pk)

    def perform(self, request, lab_loan):
        raise NotImplementedError

    @staticmethod
    def valid(form):
        if not form.is_valid():
            errors = [e for field_errors in form.errors.values() for e in field_errors]
            raise ValidationError(errors)
        return form.cleaned_data


class VerifyView(_LoanActionView):
    success_message = "Disponibilidade verificada. O pedido segue para o professor."

    def perform(self, request, lab_loan):
        services.verify(request.user, lab_loan)


class ApproveView(_LoanActionView):
    success_message = "Pedido aprovado. A equipe já pode separar o material."

    def perform(self, request, lab_loan):
        form = ApproveForm(request.POST, lab_loan=lab_loan)
        data = self.valid(form)
        services.approve(
            request.user,
            lab_loan,
            quantities=form.quantities(),
            due_date=data["due_date"],
            justification=data["justification"],
        )


class RejectView(_LoanActionView):
    success_message = "Pedido reprovado. O requerente e a equipe serão avisados."

    def perform(self, request, lab_loan):
        services.reject(
            request.user, lab_loan, reason=self.valid(ReasonForm(request.POST))["reason"]
        )


class SeparateView(_LoanActionView):
    success_message = "Material separado. O requerente será avisado para retirar."

    def perform(self, request, lab_loan):
        data = self.valid(SeparateForm(request.POST))
        services.separate(request.user, lab_loan, confirm_registration=data["confirm_registration"])


@method_decorator(rate_limit("term_upload", limit=10, window=600), name="dispatch")
class TermUploadView(_LoanActionView):
    success_message = "Termo assinado recebido. A retirada está liberada."

    def perform(self, request, lab_loan):
        form = TermUploadForm(request.POST, request.FILES)
        services.upload_signed_term(request.user, lab_loan, self.valid(form)["file"])


class CheckOutView(_LoanActionView):
    success_message = "Retirada registrada."

    def perform(self, request, lab_loan):
        services.check_out(request.user, lab_loan)


class ReturnView(_LoanActionView):
    success_message = "Devolução registrada."

    def perform(self, request, lab_loan):
        form = ReturnForm(request.POST, lab_loan=lab_loan)
        data = self.valid(form)
        services.register_return(
            request.user,
            lab_loan,
            results=form.results(),
            occurrence_description=data["occurrence_description"],
        )


class WithdrawView(_LoanActionView):
    success_message = "Você desistiu do pedido."

    def perform(self, request, lab_loan):
        reason = self.valid(OptionalReasonForm(request.POST))["reason"]
        services.withdraw(request.user, lab_loan, reason=reason)


# ---------------------------------------------------------------------------
# Termo de responsabilidade
# ---------------------------------------------------------------------------
class TermPdfView(LoginRequiredMixin, View):
    """Termo gerado pelo sistema, para o requerente baixar e assinar."""

    def get(self, request, pk):
        lab_loan = get_object_or_404(LabLoan, pk=pk)
        if not policies.can_view_term(request.user, lab_loan):
            raise PermissionDenied
        if not lab_loan.term_code:
            messages.error(request, "O termo é gerado depois da aprovação do pedido.")
            return redirect("loans:detail", pk=pk)
        response = HttpResponse(terms.build_pdf(lab_loan), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="termo-{lab_loan.term_code}.pdf"'
        return response


class SignedTermView(LoginRequiredMixin, View):
    """Arquivo assinado, servido só pelo sistema (armazenamento privado)."""

    def get(self, request, pk):
        signed = get_object_or_404(SignedTerm.objects.select_related("lab_loan"), pk=pk)
        if not policies.can_view_term(request.user, signed.lab_loan):
            raise PermissionDenied
        return FileResponse(
            signed.file.open("rb"),
            content_type="application/pdf",
            as_attachment=True,
            filename=f"termo-assinado-{signed.lab_loan.term_code}.pdf",
        )


# ---------------------------------------------------------------------------
# Bloqueios
# ---------------------------------------------------------------------------
class BlocksView(LoginRequiredMixin, TemplateView):
    """Bloqueios ativos nos laboratórios da equipe; o professor libera os de ocorrência."""

    template_name = "loans/blocks.html"

    def get_context_data(self, **kwargs):
        user = self.request.user
        if not LabQueueView(request=self.request).get_labs():
            raise PermissionDenied
        active = UserBlock.objects.active().select_related(
            "user", "laboratory__course__center", "lab_loan", "occurrence"
        )
        rows = [
            (block, policies.can_release_block(user, block))
            for block in active
            if can_act_as_lab_assistant(user, block.laboratory)
            or policies.can_release_block(user, block)
        ]
        return {**super().get_context_data(**kwargs), "blocks": rows, "form": ReleaseForm()}


class ReleaseBlockView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        block = get_object_or_404(UserBlock, pk=pk)
        form = ReleaseForm(request.POST)
        try:
            if not form.is_valid():
                raise ValidationError("O memorando explicativo é obrigatório.")
            services.release_block(request.user, block, memo=form.cleaned_data["memo"])
        except (ValidationError, PermissionDenied) as error:
            _errors(request, error)
        else:
            messages.success(request, f"Bloqueio de {block.user.full_name} liberado.")
        return redirect("loans:blocks")
