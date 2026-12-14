from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.EquipmentListView.as_view(), name="list"),
    path("novo/", views.EquipmentCreateView.as_view(), name="create"),
    path("pendencias/", views.PendingChangesView.as_view(), name="pending_changes"),
    path("pendencias/<int:pk>/decidir/", views.DecideChangeView.as_view(), name="decide_change"),
    path("transferencias/", views.TransferListView.as_view(), name="transfers"),
    path(
        "transferencias/<int:pk>/decidir/",
        views.DecideTransferView.as_view(),
        name="decide_transfer",
    ),
    path("importar/", views.ImportView.as_view(), name="import"),
    path("importar/confirmar/", views.ImportConfirmView.as_view(), name="import_confirm"),
    path("importar/modelo.csv", views.import_template, name="import_template"),
    path("<int:pk>/", views.EquipmentDetailView.as_view(), name="detail"),
    path("<int:pk>/editar/", views.EquipmentUpdateView.as_view(), name="update"),
    path("<int:pk>/movimentar/", views.StockMovementView.as_view(), name="stock"),
    path("<int:pk>/baixa/", views.WriteOffView.as_view(), name="write_off"),
    path("<int:pk>/inativar/", views.EquipmentDeactivateView.as_view(), name="deactivate"),
    path("<int:pk>/transferir/", views.TransferRequestView.as_view(), name="transfer_request"),
]
