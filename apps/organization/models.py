"""Estrutura organizacional e atribuições de papel (especificação, seções 3 e 5)."""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.models import NoDeleteQuerySet, SoftDeleteModel, TimeStampedModel


class Center(TimeStampedModel, SoftDeleteModel):
    name = models.CharField("nome", max_length=200, unique=True)
    acronym = models.CharField("sigla", max_length=20, blank=True)

    class Meta:
        verbose_name = "centro"
        verbose_name_plural = "centros"
        ordering = ["name"]

    def __str__(self):
        return self.acronym or self.name


class Course(TimeStampedModel, SoftDeleteModel):
    center = models.ForeignKey(
        Center, verbose_name="centro", on_delete=models.PROTECT, related_name="courses"
    )
    name = models.CharField("nome", max_length=200)

    class Meta:
        verbose_name = "curso"
        verbose_name_plural = "cursos"
        ordering = ["center__name", "name"]
        constraints = [
            models.UniqueConstraint(fields=["center", "name"], name="organization_course_unique"),
        ]

    def __str__(self):
        return self.name


class Laboratory(TimeStampedModel, SoftDeleteModel):
    course = models.ForeignKey(
        Course, verbose_name="curso", on_delete=models.PROTECT, related_name="laboratories"
    )
    name = models.CharField("nome", max_length=200)
    room = models.CharField(
        "sala / bloco",
        max_length=120,
        blank=True,
        help_text="Onde o laboratório fica (ex.: Bloco B, sala 12).",
    )

    class Meta:
        verbose_name = "laboratório"
        verbose_name_plural = "laboratórios"
        ordering = ["course__center__name", "course__name", "name"]
        constraints = [
            models.UniqueConstraint(fields=["course", "name"], name="organization_lab_unique"),
        ]

    def __str__(self):
        return self.name

    @property
    def center(self):
        return self.course.center


class Role(models.TextChoices):
    SYSTEM_ADMIN = "SYSTEM_ADMIN", "Administrador"
    CENTER_DIRECTOR = "CENTER_DIRECTOR", "Diretor de centro"
    COURSE_DIRECTOR = "COURSE_DIRECTOR", "Diretor de curso"
    LAB_PROFESSOR = "LAB_PROFESSOR", "Professor responsável"
    LAB_ASSISTANT = "LAB_ASSISTANT", "Bolsista de laboratório"
    CENTER_ASSISTANT = "CENTER_ASSISTANT", "Bolsista de centro"
    COURSE_ASSISTANT = "COURSE_ASSISTANT", "Bolsista de curso"


class Scope(models.TextChoices):
    GLOBAL = "global", "Global"
    CENTER = "center", "Centro"
    COURSE = "course", "Curso"
    LABORATORY = "laboratory", "Laboratório"


# Escopo exigido por cada papel.
ROLE_SCOPE = {
    Role.SYSTEM_ADMIN: Scope.GLOBAL,
    Role.CENTER_DIRECTOR: Scope.CENTER,
    Role.CENTER_ASSISTANT: Scope.CENTER,
    Role.COURSE_DIRECTOR: Scope.COURSE,
    Role.COURSE_ASSISTANT: Scope.COURSE,
    Role.LAB_PROFESSOR: Scope.LABORATORY,
    Role.LAB_ASSISTANT: Scope.LABORATORY,
}


def _roles_with_scope(scope):
    return [role for role, s in ROLE_SCOPE.items() if s == scope]


def _scope_condition():
    """Cada papel preenche exatamente o campo do seu escopo (e nenhum outro)."""
    only_center = Q(center__isnull=False, course__isnull=True, laboratory__isnull=True)
    only_course = Q(center__isnull=True, course__isnull=False, laboratory__isnull=True)
    only_lab = Q(center__isnull=True, course__isnull=True, laboratory__isnull=False)
    none = Q(center__isnull=True, course__isnull=True, laboratory__isnull=True)
    return (
        (Q(role__in=_roles_with_scope(Scope.GLOBAL)) & none)
        | (Q(role__in=_roles_with_scope(Scope.CENTER)) & only_center)
        | (Q(role__in=_roles_with_scope(Scope.COURSE)) & only_course)
        | (Q(role__in=_roles_with_scope(Scope.LABORATORY)) & only_lab)
    )


class RoleAssignmentQuerySet(NoDeleteQuerySet):
    def active(self):
        return self.filter(ended_at__isnull=True)


class RoleAssignment(TimeStampedModel):
    """Liga um usuário a um papel dentro de um escopo.

    Atribuições nunca são apagadas: são encerradas (ended_at), preservando o
    histórico de quem exerceu cada função e quando.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuário",
        on_delete=models.PROTECT,
        related_name="role_assignments",
    )
    role = models.CharField("papel", max_length=32, choices=Role.choices)
    center = models.ForeignKey(
        Center,
        verbose_name="centro",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="role_assignments",
    )
    course = models.ForeignKey(
        Course,
        verbose_name="curso",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="role_assignments",
    )
    laboratory = models.ForeignKey(
        Laboratory,
        verbose_name="laboratório",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="role_assignments",
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="atribuído por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    started_at = models.DateTimeField("início", default=timezone.now)
    ended_at = models.DateTimeField("encerrado em", null=True, blank=True)
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="encerrado por",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    end_reason = models.TextField("motivo do encerramento", blank=True)

    objects = RoleAssignmentQuerySet.as_manager()

    class Meta:
        verbose_name = "atribuição de papel"
        verbose_name_plural = "atribuições de papel"
        ordering = ["-started_at"]
        constraints = [
            models.CheckConstraint(
                condition=_scope_condition(),
                name="organization_assignment_scope_matches_role",
                violation_error_message="O escopo informado não corresponde ao papel.",
            ),
            models.UniqueConstraint(
                fields=["user", "role", "center", "course", "laboratory"],
                condition=Q(ended_at__isnull=True),
                nulls_distinct=False,
                name="organization_assignment_unique_active",
                violation_error_message="Este usuário já possui este papel neste escopo.",
            ),
            models.UniqueConstraint(
                fields=["center"],
                condition=Q(role=Role.CENTER_DIRECTOR, ended_at__isnull=True),
                name="organization_one_active_center_director",
                violation_error_message="Este centro já tem um diretor ativo.",
            ),
            models.UniqueConstraint(
                fields=["course"],
                condition=Q(role=Role.COURSE_DIRECTOR, ended_at__isnull=True),
                name="organization_one_active_course_director",
                violation_error_message="Este curso já tem um diretor ativo.",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "ended_at"], name="organization_assign_user_idx"),
        ]

    def __str__(self):
        scope = self.scope_object
        suffix = f" — {scope}" if scope else ""
        return f"{self.user.full_name}: {self.get_role_display()}{suffix}"

    def delete(self, *args, **kwargs):
        raise PermissionError("Atribuições não são apagadas. Encerre a atribuição.")

    @property
    def is_active(self):
        return self.ended_at is None

    @property
    def scope_object(self):
        return self.laboratory or self.course or self.center
