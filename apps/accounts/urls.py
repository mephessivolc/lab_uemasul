from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("entrar/", views.LoginView.as_view(), name="login"),
    path("sair/", views.LogoutView.as_view(), name="logout"),
    path("cadastro/", views.SignUpView.as_view(), name="signup"),
    path("termo-de-uso/", views.TermsView.as_view(), name="terms"),
    path("perfil/", views.ProfileView.as_view(), name="profile"),
    path("perfil/senha/", views.PasswordChangeView.as_view(), name="password_change"),
    path("senha/recuperar/", views.PasswordResetView.as_view(), name="password_reset"),
    path(
        "senha/recuperar/enviado/",
        views.PasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "senha/definir/<uidb64>/<token>/",
        views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "senha/definir/concluido/",
        views.PasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path("usuarios/pendentes/", views.PendingRegistrationsView.as_view(), name="pending_list"),
    path(
        "usuarios/<int:pk>/confirmar/",
        views.ConfirmRegistrationView.as_view(),
        name="confirm_registration",
    ),
    path("usuarios/novo/", views.StaffRegisterUserView.as_view(), name="register_user"),
    # Verificação em duas etapas
    path("entrar/verificacao/", views.TwoFactorVerifyView.as_view(), name="two_factor_verify"),
    path(
        "entrar/configurar-verificacao/",
        views.TwoFactorLoginSetupView.as_view(),
        name="two_factor_login_setup",
    ),
    path("perfil/verificacao/", views.TwoFactorManageView.as_view(), name="two_factor_manage"),
    path(
        "perfil/verificacao/ativar/",
        views.TwoFactorEnableView.as_view(),
        name="two_factor_enable",
    ),
    path(
        "perfil/verificacao/desativar/",
        views.TwoFactorDisableView.as_view(),
        name="two_factor_disable",
    ),
    path(
        "perfil/verificacao/novos-codigos/",
        views.RecoveryCodesRegenerateView.as_view(),
        name="two_factor_recovery_codes",
    ),
]
