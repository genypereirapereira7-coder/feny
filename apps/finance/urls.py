from django.urls import path

from apps.finance import views

urlpatterns = [path("comprovante/<str:token>/", views.ver_comprovante, name="comprovante-ver")]
