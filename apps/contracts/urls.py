from django.urls import path

from apps.contracts import views

urlpatterns = [
    path("contrato/<str:token>/", views.ver_contrato, name="contrato-ver"),
    path("contrato/<str:token>/assinar/", views.assinar_contrato, name="contrato-assinar"),
]
