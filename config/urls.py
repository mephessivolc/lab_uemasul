from allauth.socialaccount import views as social_views
from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from apps.accounts import views as account_views

admin.site.site_header = "Administração — Laboratórios UEMASUL"
admin.site.site_title = "Laboratórios UEMASUL"
admin.site.index_title = "Painel administrativo"

# Rotas do allauth usadas apenas pelo login com Google. As rotas de conta do
# allauth (entrar, cadastro, senha) NÃO são publicadas: o sistema usa as suas.
google_urlpatterns = [
    path("", include("allauth.socialaccount.providers.google.urls")),  # google/login/...
    path("google/cadastro/", social_views.signup, name="socialaccount_signup"),
    path("google/cancelado/", social_views.login_cancelled, name="socialaccount_login_cancelled"),
    path("google/erro/", social_views.login_error, name="socialaccount_login_error"),
]

# Nomes que o allauth usa internamente, apontando para as telas do sistema.
allauth_aliases = [
    path("entrar/", account_views.LoginView.as_view(), name="account_login"),
    path("perfil/", account_views.ProfileView.as_view(), name="socialaccount_connections"),
    path("conta-inativa/", account_views.GoogleDeniedView.as_view(), name="account_inactive"),
]

urlpatterns = [
    # A entrada do painel administrativo passa pela tela de login do sistema.
    path(f"{settings.ADMIN_URL}login/", account_views.AdminLoginRedirectView.as_view()),
    path(settings.ADMIN_URL, admin.site.urls),
    path("", include("apps.core.urls")),
    path("", include("apps.accounts.urls")),
    path("equipamentos/", include("apps.inventory.urls")),
    path("emprestimos/", include("apps.loans.urls")),
    path("auditoria/", include("apps.audit.urls")),
    path("contas/", include(google_urlpatterns)),
    *allauth_aliases,
]

if settings.DEBUG:
    from django.conf.urls.static import static

    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
