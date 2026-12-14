"""Painel administrativo da organização (uso do ADM).

Atribuições criadas ou encerradas aqui passam pelos mesmos serviços usados
pelas telas do sistema, garantindo as mesmas validações e o mesmo histórico.
"""

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError

from . import policies, services
from .models import Center, Course, Laboratory, RoleAssignment


class NoDeleteAdminMixin:
    """Nenhum registro é apagado (especificação, seção 0): use "ativo"."""

    def has_delete_permission(self, request, obj=None):
        return False


class CourseInline(admin.TabularInline):
    model = Course
    extra = 0
    fields = ("name", "is_active")
    can_delete = False
    show_change_link = True


class LaboratoryInline(admin.TabularInline):
    model = Laboratory
    extra = 0
    fields = ("name", "room", "is_active")
    can_delete = False
    show_change_link = True


@admin.register(Center)
class CenterAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    list_display = ("name", "acronym", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "acronym")
    inlines = [CourseInline]


@admin.register(Course)
class CourseAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    list_display = ("name", "center", "is_active")
    list_filter = ("is_active", "center")
    search_fields = ("name",)
    inlines = [LaboratoryInline]


@admin.register(Laboratory)
class LaboratoryAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    list_display = ("name", "course", "center_display", "room", "is_active")
    list_filter = ("is_active", "course__center", "course")
    search_fields = ("name", "room")

    @admin.display(description="centro")
    def center_display(self, obj):
        return obj.course.center


class RoleAssignmentForm(forms.ModelForm):
    """Valida escopo e permissão no próprio formulário, exibindo os erros na tela."""

    class Meta:
        model = RoleAssignment
        fields = ("user", "role", "center", "course", "laboratory")

    def clean(self):
        data = super().clean()
        if self.instance.pk or self.errors:
            return data
        scope = {k: data.get(k) for k in ("center", "course", "laboratory")}
        services.validate_scope(data.get("role"), **scope)
        if not policies.can_assign_role(self.request.user, data.get("role"), **scope):
            raise ValidationError("Você não tem permissão para atribuir este papel neste escopo.")
        return data


@admin.register(RoleAssignment)
class RoleAssignmentAdmin(NoDeleteAdminMixin, admin.ModelAdmin):
    form = RoleAssignmentForm
    list_display = ("user", "role", "scope_display", "started_at", "ended_at", "assigned_by")
    list_filter = ("role", "ended_at")
    search_fields = ("user__full_name", "user__email")
    autocomplete_fields = ("user",)
    actions = ["end_selected"]

    @admin.display(description="escopo")
    def scope_display(self, obj):
        return obj.scope_object or "Global"

    def get_fields(self, request, obj=None):
        if obj is None:
            return ("user", "role", "center", "course", "laboratory")
        return (
            "user",
            "role",
            "center",
            "course",
            "laboratory",
            "assigned_by",
            "started_at",
            "ended_at",
            "ended_by",
            "end_reason",
        )

    def get_readonly_fields(self, request, obj=None):
        # Atribuições não são editadas: encerre e crie outra.
        return self.get_fields(request, obj) if obj else ()

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.request = request
        return form

    def save_model(self, request, obj, form, change):
        if change:
            return
        created = services.assign_role(
            request.user,
            obj.user,
            obj.role,
            center=obj.center,
            course=obj.course,
            laboratory=obj.laboratory,
        )
        obj.pk = created.pk

    @admin.action(description="Encerrar as atribuições selecionadas")
    def end_selected(self, request, queryset):
        ended = 0
        for assignment in queryset.active():
            try:
                services.end_assignment(
                    request.user, assignment, reason="Encerrada pelo painel administrativo."
                )
                ended += 1
            except (PermissionDenied, ValidationError) as error:
                messages.error(request, f"{assignment}: {error}")
        if ended:
            messages.success(request, f"{ended} atribuição(ões) encerrada(s).")
