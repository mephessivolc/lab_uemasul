from django.urls import path

from . import views

app_name = "loans"

urlpatterns = [
    path("carrinho/", views.CartView.as_view(), name="cart"),
    path("carrinho/adicionar/<int:pk>/", views.CartAddView.as_view(), name="cart_add"),
    path("meus/", views.MyLoansView.as_view(), name="my_loans"),
    path("laboratorio/", views.LabQueueView.as_view(), name="lab_queue"),
    path("bloqueios/", views.BlocksView.as_view(), name="blocks"),
    path("bloqueios/<int:pk>/liberar/", views.ReleaseBlockView.as_view(), name="release_block"),
    path("termos/<int:pk>/", views.SignedTermView.as_view(), name="signed_term"),
    path("<int:pk>/", views.LabLoanDetailView.as_view(), name="detail"),
    path("<int:pk>/verificar/", views.VerifyView.as_view(), name="verify"),
    path("<int:pk>/aprovar/", views.ApproveView.as_view(), name="approve"),
    path("<int:pk>/reprovar/", views.RejectView.as_view(), name="reject"),
    path("<int:pk>/separar/", views.SeparateView.as_view(), name="separate"),
    path("<int:pk>/termo.pdf", views.TermPdfView.as_view(), name="term_pdf"),
    path("<int:pk>/termo-assinado/", views.TermUploadView.as_view(), name="term_upload"),
    path("<int:pk>/retirada/", views.CheckOutView.as_view(), name="checkout"),
    path("<int:pk>/devolucao/", views.ReturnView.as_view(), name="return"),
    path("<int:pk>/desistir/", views.WithdrawView.as_view(), name="withdraw"),
]
