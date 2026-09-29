from django.urls import path

from apps.railway.api.views import RailwayProjectsView

urlpatterns = [
    path("railway/projects/", RailwayProjectsView.as_view(), name="railway-projects"),
]
