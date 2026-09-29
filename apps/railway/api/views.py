from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.railway import client
from apps.railway.exceptions import RailwayError


class RailwayProjectsView(APIView):
    """`GET /api/v1/railway/projects/` — os projetos hospedados na Railway, com
    serviços e URLs de produção. Só leitura e autenticado (é painel interno)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            projetos = client.listar_projetos()
        except RailwayError as exc:
            return Response({"detail": str(exc)}, status=502)
        return Response({"projects": projetos})
