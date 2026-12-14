from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin


class PolicyRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Exige login e uma política de permissão.

    Visitante sem login é enviado à tela de entrada; usuário logado sem
    permissão recebe a página 403. Subclasses implementam `has_policy()`.
    """

    def has_policy(self) -> bool:
        raise NotImplementedError

    def test_func(self):
        return self.has_policy()

    def handle_no_permission(self):
        self.raise_exception = self.request.user.is_authenticated
        return super().handle_no_permission()
