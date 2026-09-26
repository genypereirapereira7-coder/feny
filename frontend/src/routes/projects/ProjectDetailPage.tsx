import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ArrowLeft, SkipForward } from "lucide-react"
import { useNavigate, useParams } from "react-router-dom"

import { FluxoProjeto } from "../../components/FluxoProjeto"
import { Button, Card, ErrorState, Spinner, StatusBadge } from "../../components/ui"
import { api } from "../../lib/api"
import { formatBRL } from "../../lib/format"
import { PAINEL } from "../../lib/rotas"
import { extrairMensagemErro, useToast } from "../../lib/toast"
import { useLookup } from "../../lib/useLookup"
import type { Customer, Project, ProjectStatus, User } from "../../lib/types"

/** A ação natural de cada etapa — a que o sistema sabe nomear com precisão.
 *  Quando não há uma, sobra o avanço manual, que serve pra qualquer etapa. */
const PROXIMA_ACAO: Partial<Record<ProjectStatus, { rota: string; label: string }>> = {
  INITIAL_PAYMENT_CONFIRMED: { rota: "start-development", label: "Iniciar desenvolvimento" },
  IN_DEVELOPMENT: { rota: "complete-development", label: "Concluir desenvolvimento" },
  AWAITING_CLIENT_ACCEPTANCE: { rota: "accept", label: "Registrar aceite do cliente" },
  FINAL_PAYMENT_CONFIRMED: { rota: "mark-delivered", label: "Marcar como entregue" },
  DELIVERED: { rota: "enter-maintenance", label: "Entrar em manutenção" },
}

/** Etapas em que o sistema espera um evento externo (pagamento) pra andar
 *  sozinho. São justamente as que travam quando o cliente paga por fora. */
const ESPERA_EVENTO: ProjectStatus[] = [
  "APPROVED",
  "AWAITING_INITIAL_PAYMENT",
  "AWAITING_FINAL_PAYMENT",
  "ACCEPTED",
]

export function ProjectDetailPage() {
  const { id } = useParams<{ id: string }>()
  const toast = useToast()
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const { data: projeto, isLoading, isError } = useQuery({
    queryKey: ["project", id],
    queryFn: async () => (await api.get<Project>(`/projects/${id}/`)).data,
  })
  const { data: clientes } = useLookup<Customer>("customers", "/customers/", (c) => c.legal_name)
  const { data: usuarios } = useLookup<User>("users-lookup", "/users/", (u) => u.username)

  const avancar = useMutation({
    mutationFn: (rota: string) => api.post(`/projects/${id}/${rota}/`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project", id] })
      queryClient.invalidateQueries({ queryKey: ["projects"] })
      toast.success("Projeto atualizado.")
    },
    onError: (erro: unknown) => toast.error(extrairMensagemErro(erro, "Não foi possível avançar o projeto.")),
  })

  if (isLoading) return <Spinner />
  if (isError || !projeto) return <ErrorState message="Não foi possível carregar este projeto." />

  const proxima = PROXIMA_ACAO[projeto.status]
  const podeAvancarNaMao = projeto.status !== "DELIVERED" && projeto.status !== "MAINTENANCE"
  const travadoEsperandoEvento = ESPERA_EVENTO.includes(projeto.status)

  return (
    <div className="mx-auto max-w-4xl">
      <button
        type="button"
        onClick={() => navigate(`${PAINEL}/projetos`)}
        className="mb-4 flex items-center gap-1 text-sm text-slate-400 hover:text-slate-200"
      >
        <ArrowLeft size={14} /> Projetos
      </button>

      <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">{projeto.name}</h1>
          <p className="mt-1 text-sm text-slate-500">{clientes?.[projeto.customer] ?? projeto.customer}</p>
        </div>
        <div className="text-right">
          <StatusBadge status={projeto.status} />
          <p className="mt-1 text-sm font-medium text-slate-200">{formatBRL(projeto.amount)}</p>
        </div>
      </div>

      <div className="grid gap-6 sm:grid-cols-[1.4fr_1fr]">
        <Card className="p-5">
          <p className="mb-5 text-sm font-medium text-slate-300">Onde este projeto está</p>
          <FluxoProjeto status={projeto.status} />

          <div className="mt-6 space-y-2 border-t border-slate-800 pt-4">
            {proxima && (
              <Button
                className="w-full"
                disabled={avancar.isPending}
                onClick={() => avancar.mutate(proxima.rota)}
              >
                {proxima.label}
              </Button>
            )}

            {podeAvancarNaMao && (
              <>
                <Button
                  variant="secondary"
                  className="flex w-full items-center justify-center gap-2"
                  disabled={avancar.isPending}
                  onClick={() => {
                    if (window.confirm("Empurrar o projeto para a próxima etapa? Isso fica registrado como avanço manual.")) {
                      avancar.mutate("avancar-etapa")
                    }
                  }}
                >
                  <SkipForward size={14} />
                  Avançar etapa na mão
                </Button>
                <p className="text-xs leading-relaxed text-slate-500">
                  {travadoEsperandoEvento
                    ? "Esta etapa só anda sozinha quando o pagamento é confirmado. Se o cliente pagou por fora, use o avanço manual."
                    : "Use quando o sistema não tem como saber que a etapa terminou."}
                </p>
              </>
            )}
          </div>
        </Card>

        <Card className="space-y-4 p-5">
          <p className="text-sm font-medium text-slate-300">Informações</p>
          <dl className="space-y-2.5 text-sm">
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Responsável</dt>
              <dd className="text-right text-slate-200">{usuarios?.[projeto.responsible] ?? "—"}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Previsão de entrega</dt>
              <dd className="text-right text-slate-200">
                {projeto.expected_delivery_at
                  ? new Date(`${projeto.expected_delivery_at}T00:00:00`).toLocaleDateString("pt-BR")
                  : "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Entregue em</dt>
              <dd className="text-right text-slate-200">
                {projeto.delivered_at ? new Date(projeto.delivered_at).toLocaleDateString("pt-BR") : "—"}
              </dd>
            </div>
          </dl>

          {projeto.description && (
            <div className="border-t border-slate-800 pt-3">
              <p className="mb-1 text-xs text-slate-500">Descrição</p>
              <p className="text-sm leading-relaxed text-slate-300">{projeto.description}</p>
            </div>
          )}

          <div className="border-t border-slate-800 pt-3">
            <button
              type="button"
              onClick={() => navigate(`${PAINEL}/clientes/${projeto.customer}`)}
              className="text-sm text-indigo-400 hover:underline"
            >
              Ver ficha do cliente →
            </button>
          </div>
        </Card>
      </div>
    </div>
  )
}
