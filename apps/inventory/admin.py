"""Painel administrativo do inventário.

Unidades e categorias são mantidas aqui pelo ADM. Equipamentos, movimentações,
pendências e transferências ficam para consulta: as operações passam pelas
telas do sistema, que aplicam as regras e registram o livro de movimentações.
"""

from django.contrib import admin

from .models import (
    Equipment,
    EquipmentCategory,
    EquipmentChangeRequest,
    StockMovement,
    TransferRequest,
    UnitOfMeasure,
)


class NoDeleteAdmin(admin.ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnlyAdmin(NoDeleteAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(UnitOfMeasure)
class UnitOfMeasureAdmin(NoDeleteAdmin):
    list_display = ("name", "symbol", "dimension", "decimal_places", "is_active")
    list_filter = ("dimension", "is_active")


@admin.register(EquipmentCategory)
class EquipmentCategoryAdmin(NoDeleteAdmin):
    list_display = ("name", "behavior", "is_active")
    list_filter = ("behavior", "is_active")


@admin.register(Equipment)
class EquipmentAdmin(ReadOnlyAdmin):
    list_display = ("code", "name", "laboratory", "category", "unit", "is_active")
    list_filter = ("is_active", "category", "laboratory__course__center", "laboratory")
    search_fields = ("code", "name", "patrimony")


@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "equipment", "kind", "quantity", "created_by", "reference")
    list_filter = ("kind",)
    search_fields = ("equipment__code", "equipment__name", "reference")
    date_hierarchy = "created_at"


@admin.register(EquipmentChangeRequest)
class EquipmentChangeRequestAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "kind", "laboratory", "requested_by", "status", "decided_by")
    list_filter = ("status", "kind")


@admin.register(TransferRequest)
class TransferRequestAdmin(ReadOnlyAdmin):
    list_display = (
        "created_at",
        "source_equipment",
        "destination_laboratory",
        "quantity",
        "status",
    )
    list_filter = ("status",)
