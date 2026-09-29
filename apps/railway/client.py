"""Única camada que fala HTTP com a API pública da Railway (GraphQL).

Lista os projetos hospedados, com os serviços e a URL de produção de cada um.
Sem `RAILWAY_API_TOKEN` configurado, devolve lista vazia — a integração é
opcional e nunca derruba a tela de projetos.
"""

import requests
from django.conf import settings

from apps.railway.exceptions import RailwayError

_ENDPOINT = "https://backboard.railway.app/graphql/v2"
_TIMEOUT_SEGUNDOS = 15

# A resposta GraphQL vem aninhada (workspaces → projects → services →
# serviceInstances → domains). O que a tela precisa é uma lista plana, então
# `_achatar` faz essa conversão. `serviceDomains` carrega a URL pública do
# deploy (ex.: feny-production.up.railway.app).
_QUERY = """
{
  me {
    workspaces {
      projects {
        edges {
          node {
            id
            name
            services {
              edges {
                node {
                  id
                  name
                  serviceInstances {
                    edges {
                      node {
                        domains {
                          serviceDomains { domain }
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


def listar_projetos() -> list[dict]:
    """Projetos hospedados na Railway, cada um com serviços e URLs de produção.

    Formato devolvido (já achatado pra facilitar o frontend):
    [{"id": ..., "name": ..., "services": [{"id": ..., "name": ..., "urls": [...]}]}]
    """
    token = settings.RAILWAY_API_TOKEN
    if not token:
        return []

    try:
        resposta = requests.post(
            _ENDPOINT,
            json={"query": _QUERY},
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            timeout=_TIMEOUT_SEGUNDOS,
        )
    except requests.exceptions.RequestException as exc:
        raise RailwayError(f"Falha de rede ao consultar a Railway: {exc}") from exc

    if not resposta.ok:
        raise RailwayError(f"A Railway recusou a consulta: {resposta.status_code} {resposta.text}")

    dados = resposta.json()
    if "errors" in dados:
        mensagem = "; ".join(str(e.get("message")) for e in dados["errors"])
        raise RailwayError(f"A Railway devolveu erro: {mensagem}")

    return _achatar(dados)


def _achatar(dados: dict) -> list[dict]:
    projetos = []
    workspaces = (dados.get("data") or {}).get("me", {}).get("workspaces", [])
    for ws in workspaces:
        for edge in (ws.get("projects") or {}).get("edges", []):
            node = edge.get("node") or {}
            servicos = []
            for s_edge in (node.get("services") or {}).get("edges", []):
                s_node = s_edge.get("node") or {}
                urls = []
                for i_edge in (s_node.get("serviceInstances") or {}).get("edges", []):
                    i_node = i_edge.get("node") or {}
                    for dom in (i_node.get("domains") or {}).get("serviceDomains", []):
                        if dom.get("domain"):
                            urls.append(dom["domain"])
                servicos.append({"id": s_node.get("id"), "name": s_node.get("name"), "urls": urls})
            projetos.append({"id": node.get("id"), "name": node.get("name"), "services": servicos})
    return projetos
