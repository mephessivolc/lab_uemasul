"""Painel administrativo dos empréstimos: somente consulta.

As operações passam pelas telas do sistema, que aplicam as regras, movimentam
o estoque e registram o histórico.
"""

from django.contrib import admin

from .models import LabLoan, LoanItem, LoanTransition, Occurrence, UserBlock


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class LoanItemInline(admin.TabularInline):
    model = LoanItem
    extra = 0
    fields = (
        "equipment",
        "requested_quantity",
        "approved_quantity",
        "damaged_quantity",
        "missing_quantity",
        "incomplete_kits",
    )
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class TransitionInline(LoanItemInline):
    model = LoanTransition
    fields = ("created_at", "from_status", "to_status", "actor", "justification")
    readonly_fields = fields


@admin.register(LabLoan)
class LabLoanAdmin(ReadOnlyAdmin):
    list_display = ("pk", "laboratory", "requester_display", "status", "due_date", "created_at")
    list_filter = ("status", "laboratory__course__center", "laboratory")
    search_fields = ("request__requester__full_name", "term_code")
    inlines = [LoanItemInline, TransitionInline]

    @admin.display(description="requerente")
    def requester_display(self, obj):
        return obj.request.requester


@admin.register(Occurrence)
class OccurrenceAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "lab_loan", "registered_by")


@admin.register(UserBlock)
class UserBlockAdmin(ReadOnlyAdmin):
    list_display = ("user", "origin", "laboratory", "created_at", "released_at", "released_by")
    list_filter = ("origin", "released_at")
    search_fields = ("user__full_name",)
