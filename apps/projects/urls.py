from django.urls import path

from apps.projects import views

urlpatterns = [
    path("aprovacao/<str:token>/", views.ver_aprovacao, name="aprovacao-ver"),
    path("aprovacao/<str:token>/aprovar/", views.aprovar_projeto, name="aprovacao-aprovar"),
]
