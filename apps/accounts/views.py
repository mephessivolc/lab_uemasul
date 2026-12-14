from allauth.socialaccount.models import SocialAccount
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.utils.http import urlencode
from django.views import View
from django.views.generic import FormView, ListView, TemplateView

from apps.core.mixins import PolicyRequiredMixin
from apps.core.ratelimit import rate_limit

from . import (
    emails,
    lockout,
    login_policies,
    pending_login,
    policies,
    services,
    two_factor,
)
from .forms import (
    AccountPasswordChangeForm,
    AccountPasswordResetForm,
    AccountSetPasswordForm,
    LoginForm,
    ProfileForm,
    SignUpForm,
    StaffRegisterUserForm,
    TwoFactorCodeForm,
    TwoFactorSetupForm,
)
from .models import User

BACKEND = "apps.accounts.authentication.IdentifierBackend"


# ---------------------------------------------------------------------------
# Entrar e sair
# ---------------------------------------------------------------------------
class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    form_class = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        user = form.get_user()
        requirement = two_factor.login_requirement(user)
        if requirement is None:
            return super().form_valid(form)
        # Senha correta, mas ainda falta a segunda etapa: nada de login por enquanto.
        pending_login.start(
            self.request, user, next_url=self.get_success_url(), requirement=requirement
        )
        if requirement == "verify":
            return redirect("accounts:two_factor_verify")
        return redirect("accounts:two_factor_login_setup")


class AdminLoginRedirectView(View):
    """O painel administrativo usa a mesma tela de entrada do sistema, para que
    bloqueios, políticas por papel e a verificação em duas etapas valham também ali."""

    def get(self, request, *args, **kwargs):
        target = reverse("accounts:login")
        next_url = request.GET.get("next") or reverse("admin:index")
        return redirect(f"{target}?{urlencode({'next': next_url})}")

    post = get


class LogoutView(auth_views.LogoutView):
    pass


# ---------------------------------------------------------------------------
# Autocadastro e termo de uso
# ---------------------------------------------------------------------------
class TermsView(TemplateView):
    template_name = "accounts/terms.html"


@method_decorator(rate_limit("signup", limit=5, window=3600, key="ip"), name="dispatch")
class SignUpView(FormView):
    template_name = "accounts/signup.html"
    form_class = SignUpForm
    success_url = reverse_lazy("core:home")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("core:home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            user = services.register_self(
                password=data["password1"],
                **{k: data[k] for k in ("full_name", "cpf", "email", "phone", "nickname")},
                academic_number=data["academic_number"],
                workplace=data["workplace"],
            )
        except ValidationError as error:
            form.apply_service_errors(error)
            return self.form_invalid(form)
        login(self.request, user, backend=BACKEND)
        messages.success(
            self.request,
            "Cadastro realizado! Você já pode fazer requisições. A equipe do laboratório "
            "confirmará o seu cadastro antes da primeira retirada.",
        )
        return super().form_valid(form)


# ---------------------------------------------------------------------------
# Próprio cadastro e senha
# ---------------------------------------------------------------------------
class ProfileView(LoginRequiredMixin, FormView):
    template_name = "accounts/profile.html"
    form_class = ProfileForm
    success_url = reverse_lazy("accounts:profile")

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def get_context_data(self, **kwargs):
        user = self.request.user
        return {
            **super().get_context_data(**kwargs),
            "google_account": SocialAccount.objects.filter(user=user, provider="google").first(),
            "two_factor_enabled": two_factor.is_enabled(user),
        }

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            services.update_own_profile(
                self.request.user,
                **{k: data[k] for k in ("full_name", "email", "phone", "nickname")},
                academic_number=data["academic_number"],
                workplace=data["workplace"],
            )
        except ValidationError as error:
            form.apply_service_errors(error)
            return self.form_invalid(form)
        messages.success(self.request, "Cadastro atualizado.")
        return super().form_valid(form)


class PasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    form_class = AccountPasswordChangeForm
    success_url = reverse_lazy("accounts:profile")

    def form_valid(self, form):
        messages.success(self.request, "Senha alterada.")
        return super().form_valid(form)


@method_decorator(rate_limit("password_reset", limit=5, window=3600, key="ip"), name="dispatch")
class PasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset_form.html"
    form_class = AccountPasswordResetForm
    email_template_name = "accounts/emails/password_reset_body.txt"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "accounts/password_reset_done.html"


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "accounts/password_reset_confirm.html"
    form_class = AccountSetPasswordForm
    success_url = reverse_lazy("accounts:password_reset_complete")


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"


# ---------------------------------------------------------------------------
# Equipe: cadastros pendentes e cadastro de usuários
# ---------------------------------------------------------------------------
class PendingRegistrationsView(PolicyRequiredMixin, ListView):
    template_name = "accounts/pending_list.html"
    context_object_name = "pending_users"
    paginate_by = 25

    def has_policy(self):
        return policies.can_confirm_registration(self.request.user)

    def get_queryset(self):
        queryset = User.objects.filter(is_active=True, is_confirmed=False).order_by("date_joined")
        search = self.request.GET.get("q", "").strip()
        if search:
            condition = Q(full_name__icontains=search) | Q(email__icontains=search)
            digits = "".join(c for c in search if c.isdigit())
            if len(digits) == 11:
                condition |= Q(cpf=digits)
            queryset = queryset.filter(condition)
        return queryset.select_related("profile")


class ConfirmRegistrationView(PolicyRequiredMixin, View):
    http_method_names = ["post"]

    def has_policy(self):
        return policies.can_confirm_registration(self.request.user)

    def post(self, request, pk):
        user = get_object_or_404(User, pk=pk)
        try:
            services.confirm_registration(request.user, user)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"Cadastro de {user.full_name} confirmado.")
        return redirect("accounts:pending_list")


@method_decorator(rate_limit("register_user", limit=30, window=3600), name="dispatch")
class StaffRegisterUserView(PolicyRequiredMixin, FormView):
    template_name = "accounts/register_user.html"
    form_class = StaffRegisterUserForm
    success_url = reverse_lazy("accounts:register_user")

    def has_policy(self):
        return policies.can_register_user(self.request.user)

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            user = services.register_by_staff(
                self.request.user,
                **{k: data[k] for k in ("full_name", "cpf", "email", "phone", "nickname")},
                academic_number=data["academic_number"],
                workplace=data["workplace"],
            )
        except ValidationError as error:
            form.apply_service_errors(error)
            return self.form_invalid(form)
        emails.send_welcome_email(self.request, user, self.request.user)
        messages.success(
            self.request,
            f"{user.full_name} foi cadastrado(a). Um e-mail com o link para definir a senha "
            f"foi enviado para {user.email}.",
        )
        return super().form_valid(form)


# ---------------------------------------------------------------------------
# Verificação em duas etapas — durante o login
# ---------------------------------------------------------------------------
class TwoFactorVerifyView(FormView):
    template_name = "accounts/two_factor/verify.html"
    form_class = TwoFactorCodeForm

    def dispatch(self, request, *args, **kwargs):
        self.pending_user, self.pending = pending_login.get(request)
        if self.pending_user is None or self.pending["requirement"] != "verify":
            messages.info(request, "Entre novamente para continuar.")
            return redirect("accounts:login")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        user = self.pending_user
        ip = lockout.client_ip(self.request)
        if two_factor.verify(user, form.cleaned_data["code"]):
            lockout.record_attempt(f"2fa:{user.pk}", ip, succeeded=True)
            return redirect(pending_login.complete(self.request, user))
        lockout.record_attempt(f"2fa:{user.pk}", ip, succeeded=False)
        if not pending_login.register_failure(self.request):
            messages.error(self.request, "Muitos códigos incorretos. Entre novamente.")
            return redirect("accounts:login")
        form.add_error("code", "Código inválido ou já utilizado.")
        return self.form_invalid(form)


class TwoFactorLoginSetupView(FormView):
    """Ativação obrigatória: o papel exige duas etapas e a pessoa ainda não ativou."""

    template_name = "accounts/two_factor/setup.html"
    form_class = TwoFactorSetupForm

    def dispatch(self, request, *args, **kwargs):
        self.pending_user, self.pending = pending_login.get(request)
        if self.pending_user is None or self.pending["requirement"] != "setup":
            messages.info(request, "Entre novamente para continuar.")
            return redirect("accounts:login")
        self.device = two_factor.start_setup(self.pending_user)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return {
            **super().get_context_data(**kwargs),
            "device": self.device,
            "qr_svg": two_factor.qr_code_svg(self.device),
            "mandatory": True,
        }

    def form_valid(self, form):
        try:
            codes = two_factor.confirm_setup(self.pending_user, form.cleaned_data["code"])
        except ValidationError as error:
            form.add_error("code", error)
            return self.form_invalid(form)
        next_url = pending_login.complete(self.request, self.pending_user)
        return render(
            self.request,
            "accounts/two_factor/recovery_codes.html",
            {"codes": codes, "next_url": next_url},
        )


# ---------------------------------------------------------------------------
# Verificação em duas etapas — gestão pelo próprio usuário
# ---------------------------------------------------------------------------
class TwoFactorManageView(LoginRequiredMixin, TemplateView):
    template_name = "accounts/two_factor/manage.html"

    def get_context_data(self, **kwargs):
        user = self.request.user
        return {
            **super().get_context_data(**kwargs),
            "enabled": two_factor.is_enabled(user),
            "required": login_policies.requires_two_factor(user),
            "unused_codes": two_factor.unused_recovery_codes(user),
            "form": TwoFactorCodeForm(),
        }


class TwoFactorEnableView(LoginRequiredMixin, FormView):
    template_name = "accounts/two_factor/setup.html"
    form_class = TwoFactorSetupForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and two_factor.is_enabled(request.user):
            return redirect("accounts:two_factor_manage")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        device = two_factor.start_setup(self.request.user)
        return {
            **super().get_context_data(**kwargs),
            "device": device,
            "qr_svg": two_factor.qr_code_svg(device),
            "mandatory": False,
        }

    def form_valid(self, form):
        try:
            codes = two_factor.confirm_setup(self.request.user, form.cleaned_data["code"])
        except ValidationError as error:
            form.add_error("code", error)
            return self.form_invalid(form)
        messages.success(self.request, "Verificação em duas etapas ativada.")
        return render(
            self.request,
            "accounts/two_factor/recovery_codes.html",
            {"codes": codes, "next_url": reverse("accounts:two_factor_manage")},
        )


class _TwoFactorConfirmedActionView(LoginRequiredMixin, View):
    """Ações sensíveis exigem um código atual (aplicativo ou recuperação)."""

    http_method_names = ["post"]

    def post(self, request):
        form = TwoFactorCodeForm(request.POST)
        if not form.is_valid() or not two_factor.verify(request.user, form.cleaned_data["code"]):
            messages.error(request, "Código inválido. A ação não foi realizada.")
            return redirect("accounts:two_factor_manage")
        return self.perform(request)


class TwoFactorDisableView(_TwoFactorConfirmedActionView):
    def perform(self, request):
        try:
            two_factor.disable(request.user)
        except PermissionDenied as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Verificação em duas etapas desativada.")
        return redirect("accounts:two_factor_manage")


class RecoveryCodesRegenerateView(_TwoFactorConfirmedActionView):
    def perform(self, request):
        codes = two_factor.regenerate_recovery_codes(request.user)
        return render(
            request,
            "accounts/two_factor/recovery_codes.html",
            {"codes": codes, "next_url": reverse("accounts:two_factor_manage")},
        )


class GoogleDeniedView(TemplateView):
    """Página usada pelo allauth quando o cadastro está inativo."""

    template_name = "accounts/google_denied.html"
    extra_context = {"reason": "inactive"}
