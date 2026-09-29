import { Check, ChevronRight, CircleDollarSign, Loader2 } from "lucide-react"
import type { ProjectStatus } from "../lib/types"

/**
 * O caminho do projeto, do orçamento aprovado até a entrega.
 *
 * O valor da tela é responder uma pergunta só, de longe: **onde este projeto
 * está e o que falta**. Por isso cada etapa carrega ícone e texto, nunca só
 * cor — quem não distingue verde de cinza precisa ler o mesmo estado.
 *
 * As duas etapas de dinheiro aparecem destacadas porque são as que travam o
 * fluxo na prática: enquanto não entra, nada anda.
 */

type Etapa = {
  chave: string
  rotulo: string
  status: ProjectStatus[]
  /** Etapa de pagamento: muda o ícone e ganha o selo "pago". */
  dinheiro?: boolean
}

const ETAPAS: Etapa[] = [
  { chave: "aprovado", rotulo: "Orçamento aprovado", status: ["APPROVED"] },
  { chave: "sinal", rotulo: "Sinal de 30%", status: ["AWAITING_INITIAL_PAYMENT", "INITIAL_PAYMENT_CONFIRMED"], dinheiro: true },
  { chave: "dev", rotulo: "Desenvolvimento", status: ["IN_DEVELOPMENT", "DEVELOPMENT_COMPLETED"] },
  { chave: "aceite", rotulo: "Aceito pelo cliente", status: ["AWAITING_CLIENT_ACCEPTANCE", "ACCEPTED"] },
  { chave: "saldo", rotulo: "Saldo de 70%", status: ["AWAITING_FINAL_PAYMENT", "FINAL_PAYMENT_CONFIRMED"], dinheiro: true },
  { chave: "entregue", rotulo: "Projeto entregue", status: ["DELIVERED", "MAINTENANCE"] },
]

/** Os status em que a etapa de dinheiro já foi efetivamente paga. */
const PAGO: ProjectStatus[] = ["INITIAL_PAYMENT_CONFIRMED", "FINAL_PAYMENT_CONFIRMED"]

/** Ordem real do fluxo — espelha `apps/projects/services.py::SEQUENCIA`. */
const ORDEM: ProjectStatus[] = [
  "APPROVED",
  "AWAITING_INITIAL_PAYMENT",
  "INITIAL_PAYMENT_CONFIRMED",
  "IN_DEVELOPMENT",
  "DEVELOPMENT_COMPLETED",
  "AWAITING_CLIENT_ACCEPTANCE",
  "ACCEPTED",
  "AWAITING_FINAL_PAYMENT",
  "FINAL_PAYMENT_CONFIRMED",
  "DELIVERED",
  "MAINTENANCE",
]

type Situacao = "concluida" | "atual" | "futura"

function situacaoDaEtapa(etapa: Etapa, status: ProjectStatus): Situacao {
  const atual = ORDEM.indexOf(status)
  const inicio = ORDEM.indexOf(etapa.status[0])
  const fim = ORDEM.indexOf(etapa.status[etapa.status.length - 1])
  if (atual > fim) return "concluida"
  if (atual >= inicio) return "atual"
  return "futura"
}

function detalheDaEtapa(etapa: Etapa, status: ProjectStatus): string {
  const situacao = situacaoDaEtapa(etapa, status)
  if (situacao === "futura") return ""
  if (!etapa.dinheiro) return situacao === "concluida" ? "concluído" : "em andamento"
  if (situacao === "concluida" || PAGO.includes(status)) return "pago"
  return "aguardando pagamento"
}

export function FluxoProjeto({ status, recorrente = false }: { status: ProjectStatus; recorrente?: boolean }) {
  // Cliente recorrente (mensalidade) não tem sinal nem saldo: o fluxo dele
  // pula as duas etapas de dinheiro e mostra só os andamentos do projeto.
  const etapas = recorrente ? ETAPAS.filter((etapa) => !etapa.dinheiro) : ETAPAS
  return (
    <ol className="space-y-0">
      {etapas.map((etapa, indice) => {
        const situacao = situacaoDaEtapa(etapa, status)
        const detalhe = detalheDaEtapa(etapa, status)
        const pago = etapa.dinheiro && detalhe === "pago"
        const ultima = indice === etapas.length - 1

        return (
          <li key={etapa.chave} className="flex gap-3">
            <div className="flex flex-col items-center">
              <Marcador situacao={situacao} dinheiro={etapa.dinheiro} pago={!!pago} />
              {!ultima && (
                <div
                  className={`w-px flex-1 ${situacao === "concluida" ? "bg-emerald-500/40" : "bg-slate-800"}`}
                  aria-hidden
                />
              )}
            </div>

            <div className={`pb-5 ${ultima ? "pb-0" : ""}`}>
              <p
                className={`text-sm font-medium ${
                  situacao === "futura" ? "text-slate-600" : situacao === "atual" ? "text-slate-100" : "text-slate-400"
                }`}
              >
                {etapa.rotulo}
              </p>
              {detalhe && (
                <p
                  className={`text-xs ${
                    pago ? "text-emerald-400" : situacao === "atual" ? "text-amber-400" : "text-slate-500"
                  }`}
                >
                  {detalhe}
                </p>
              )}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function Marcador({ situacao, dinheiro, pago }: { situacao: Situacao; dinheiro?: boolean; pago: boolean }) {
  const base = "flex h-7 w-7 shrink-0 items-center justify-center rounded-full"

  if (situacao === "concluida" || pago) {
    return (
      <div className={`${base} bg-emerald-500/20 text-emerald-400`}>
        <Check size={14} strokeWidth={3} />
      </div>
    )
  }
  if (situacao === "atual") {
    return (
      <div className={`${base} bg-amber-500/20 text-amber-400`}>
        {dinheiro ? <CircleDollarSign size={14} /> : <Loader2 size={14} className="animate-spin" />}
      </div>
    )
  }
  return (
    <div className={`${base} border border-slate-800 text-slate-700`}>
      <ChevronRight size={14} />
    </div>
  )
}
