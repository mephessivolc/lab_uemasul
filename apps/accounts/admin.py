from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm

from .models import LoginAttempt, LoginPolicy, Profile, TwoFactorDevice, User


class UserCreationAdminForm(BaseUserCreationForm):
    class Meta:
        model = User
        fields = ("email", "full_name", "cpf", "phone", "nickname")


class UserChangeAdminForm(UserChangeForm):
    class Meta:
        model = User
        fields = "__all__"


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    extra = 0


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    form = UserChangeAdminForm
    add_form = UserCreationAdminForm
    inlines = [ProfileInline]

    list_display = ("full_name", "email", "cpf_masked", "is_confirmed", "is_active")
    list_filter = ("is_confirmed", "is_active", "is_staff", "is_superuser")
    search_fields = ("full_name", "nickname", "email", "cpf")
    ordering = ("full_name",)
    readonly_fields = (
        "date_joined",
        "last_login",
        "confirmed_at",
        "confirmed_by",
        "terms_accepted_at",
    )

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Dados principais", {"fields": ("full_name", "nickname", "cpf", "phone")}),
        (
            "Confirmação do cadastro",
            {"fields": ("is_confirmed", "confirmed_at", "confirmed_by", "terms_accepted_at")},
        ),
        (
            "Acesso",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Datas", {"fields": ("date_joined", "last_login")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "full_name",
                    "nickname",
                    "cpf",
                    "phone",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    @admin.display(description="CPF")
    def cpf_masked(self, obj):
        return obj.cpf_masked

    def has_delete_permission(self, request, obj=None):
        # Usuários nunca são apagados (especificação, seção 4.6).
        return False


@admin.register(LoginAttempt)
class LoginAttemptAdmin(admin.ModelAdmin):
    """Consulta das tentativas de login (somente leitura)."""

    list_display = ("created_at", "identifier", "ip_address", "succeeded")
    list_filter = ("succeeded",)
    search_fields = ("identifier", "ip_address")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LoginPolicy)
class LoginPolicyAdmin(admin.ModelAdmin):
    """Exigências de login por papel (seção 4.2). Todas começam desativadas."""

    list_display = ("role", "require_google", "require_two_factor", "affected_without_google")
    list_editable = ("require_google", "require_two_factor")
    fields = ("role", "require_google", "require_two_factor")
    readonly_fields = ("role",)

    @admin.display(description="com o papel e sem conta Google vinculada")
    def affected_without_google(self, obj):
        from allauth.socialaccount.models import SocialAccount

        from apps.organization.models import RoleAssignment

        users = RoleAssignment.objects.active().filter(role=obj.role).values_list("user", flat=True)
        linked = SocialAccount.objects.filter(provider="google").values_list("user", flat=True)
        return len(set(users) - set(linked))

    def changelist_view(self, request, extra_context=None):
        from django.conf import settings

        if not settings.GOOGLE_LOGIN_ENABLED:
            self.message_user(
                request,
                "O login com Google não está configurado: a exigência de Google fica sem "
                "efeito até as credenciais serem definidas (ninguém perde o acesso).",
                level="warning",
            )
        return super().changelist_view(request, extra_context)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TwoFactorDevice)
class TwoFactorDeviceAdmin(admin.ModelAdmin):
    """Consulta. O ADM pode desativar a verificação de quem perdeu o celular e os
    códigos de recuperação (ação abaixo); a pessoa ativa de novo no perfil."""

    list_display = ("user", "created_at", "confirmed_at", "disabled_at")
    list_filter = ("disabled_at",)
    search_fields = ("user__full_name", "user__email")
    fields = ("user", "created_at", "confirmed_at", "disabled_at")
    readonly_fields = fields
    actions = ["disable_selected"]

    @admin.action(description="Desativar (pessoa perdeu o celular e os códigos)")
    def disable_selected(self, request, queryset):
        from django.utils import timezone

        now = timezone.now()
        count = 0
        for device in queryset.filter(disabled_at__isnull=True):
            device.recovery_codes.filter(used_at__isnull=True, revoked_at__isnull=True).update(
                revoked_at=now
            )
            device.disabled_at = now
            device.save(update_fields=["disabled_at"])
            count += 1
        self.message_user(request, f"{count} verificação(ões) desativada(s).")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD") or obj is None

    def has_delete_permission(self, request, obj=None):
        return False


# ---------------------------------------------------------------------------
# Modelos do allauth: só o vínculo com o Google interessa ao ADM (consulta).
# As credenciais do Google vêm das variáveis de ambiente, não do painel.
# ---------------------------------------------------------------------------
def _configure_allauth_admin():
    from allauth.account.models import EmailAddress
    from allauth.socialaccount.models import SocialAccount, SocialApp, SocialToken

    for model in (SocialApp, SocialToken, EmailAddress, SocialAccount):
        if admin.site.is_registered(model):
            admin.site.unregister(model)

    @admin.register(SocialAccount)
    class GoogleAccountAdmin(admin.ModelAdmin):
        list_display = ("user", "provider", "uid", "date_joined", "last_login")
        search_fields = ("user__full_name", "user__email", "uid")
        readonly_fields = ("user", "provider", "uid", "date_joined", "last_login", "extra_data")
        fields = readonly_fields

        def has_add_permission(self, request):
            return False

        def has_delete_permission(self, request, obj=None):
            return False


_configure_allauth_admin()
