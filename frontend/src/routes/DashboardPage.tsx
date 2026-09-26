import { useQuery } from "@tanstack/react-query"
import { ArrowDownRight, ArrowUpRight } from "lucide-react"
import { useState } from "react"
import { useNavigate } from "react-router-dom"

import { GraficoArea, type PontoSerie } from "../components/GraficoArea"
import { Card, EmptyState, Spinner } from "../components/ui"
import { api } from "../lib/api"
import { formatBRL } from "../lib/format"
import { PAINEL } from "../lib/rotas"
import type { DashboardSummary } from "../lib/types"

interface MesDeReceita {
  month: string
  revenue: string
  expenses: string
  net: string
}

const PERIODOS = [
  { meses: 6, label: "6M" },
  { meses: 12, label: "12M" },
  { meses: 24, label: "24M" },
]

const MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
const MESES_LONGOS = [
  "janeiro", "fevereiro", "março", "abril", "maio", "junho",
  "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]

function nomearMes(chave: string, longo = false): string {
  const [ano, mes] = chave.split("-").map(Number)
  const nome = (longo ? MESES_LONGOS : MESES_CURTOS)[mes - 1] ?? chave
  return longo ? `${nome} de ${ano}` : `${nome}/${String(ano).slice(2)}`
}

/** As 6 etapas do fluxo, na ordem — as mesmas do FluxoProjeto. Cada uma
 *  reúne os status que representam o mesmo momento pra quem olha de fora. */
const ETAPAS_DO_FUNIL: { rotulo: string; status: string[] }[] = [
  { rotulo: "Orçamento aprovado", status: ["APPROVED"] },
  { rotulo: "Sinal de 30%", status: ["AWAITING_INITIAL_PAYMENT", "INITIAL_PAYMENT_CONFIRMED"] },
  { rotulo: "Desenvolvimento", status: ["IN_DEVELOPMENT", "DEVELOPMENT_COMPLETED"] },
  { rotulo: "Aceito pelo cliente", status: ["AWAITING_CLIENT_ACCEPTANCE", "ACCEPTED"] },
  { rotulo: "Saldo de 70%", status: ["AWAITING_FINAL_PAYMENT", "FINAL_PAYMENT_CONFIRMED"] },
  { rotulo: "Entregue", status: ["DELIVERED", "MAINTENANCE"] },
]

export function DashboardPage() {
  const [meses, setMeses] = useState(12)
  const [verNumeros, setVerNumeros] = useState(false)

  const resumo = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: async () => (await api.get<DashboardSummary>("/dashboard/summary/")).data,
  })
  const receita = useQuery({
    queryKey: ["revenue-by-month", meses],
    queryFn: async () =>
      (await api.get<MesDeReceita[]>("/reports/revenue-by-month/", { params: { months: meses } })).data,
    // Mantém o desenho anterior enquanto recarrega: sem isso a tela pisca e
    // salta de altura a cada troca de período.
    placeholderData: (anterior) => anterior,
  })

  if (resumo.isLoading) return <Spinner />

  const dados = resumo.data
  const serie: PontoSerie[] = (receita.data ?? []).map((m) => ({
    rotulo: nomearMes(m.month),
    rotuloLongo: nomearMes(m.month, true),
    valor: Number(m.revenue),
  }))

  const atual = serie.length > 0 ? serie[serie.length - 1].valor : 0
  const anterior = serie.length > 1 ? serie[serie.length - 2].valor : 0
  const variacao = atual - anterior
  const percentual = anterior > 0 ? (variacao / anterior) * 100 : null
  const emAlta = variacao >= 0
  const totalDoPeriodo = serie.reduce((soma, p) => soma + p.valor, 0)

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-slate-100">Painel</h1>
        {/* Filtro numa linha só, acima do que ele controla. */}
        <div className="flex rounded-lg border border-slate-800 p-0.5">
          {PERIODOS.map((periodo) => (
            <button
              key={periodo.meses}
              type="button"
              onClick={() => setMeses(periodo.meses)}
              className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                meses === periodo.meses
                  ? "bg-slate-800 text-slate-100"
                  : "text-slate-500 hover:text-slate-300"
              }`}
            >
              {periodo.label}
            </button>
          ))}
        </div>
      </div>

      {dados?.finance && (
        <Card className={`p-5 transition-opacity ${receita.isFetching ? "opacity-60" : ""}`}>
          <p className="text-xs font-medium text-slate-400">
            Recebido em {serie.length > 0 ? serie[serie.length - 1].rotuloLongo : "—"}
          </p>
          {/* O número que o painel lidera: um só por tela. Figuras
              proporcionais (sem tabular-nums) porque solto e grande o
              tabular fica frouxo. */}
          <p className="mt-0.5 text-[40px] font-semibold leading-none text-slate-100 sm:text-5xl">{formatBRL(atual)}</p>

          {/* Seta + sinal carregam a direção junto da cor — nunca só a cor. */}
          <p
            className={`mt-2 flex flex-wrap items-center gap-x-1 gap-y-0.5 text-sm font-medium ${
              emAlta ? "text-emerald-400" : "text-red-400"
            }`}
          >
            {emAlta ? <ArrowUpRight size={16} /> : <ArrowDownRight size={16} />}
            {emAlta ? "+" : "−"}
            {formatBRL(Math.abs(variacao))}
            {percentual !== null && ` (${emAlta ? "+" : "−"}${Math.abs(percentual).toFixed(1)}%)`}
            <span className="font-normal text-slate-500">vs. mês anterior</span>
          </p>

          <div className="mt-4">
            {serie.length === 0 ? (
              <EmptyState message="Nenhuma receita registrada ainda." />
            ) : (
              <GraficoArea serie={serie} formatar={formatBRL} emAlta={emAlta} />
            )}
          </div>

          {serie.length > 0 && (
            <div className="mt-3 flex items-center justify-between border-t border-slate-800 pt-3 text-xs">
              <span className="text-slate-500">
                Total no período: <span className="font-medium text-slate-300">{formatBRL(totalDoPeriodo)}</span>
              </span>
              {/* Todo valor do gráfico continua alcançável sem passar o
                  ponteiro — a tabela é o caminho de quem não usa hover. */}
              <button
                type="button"
                onClick={() => setVerNumeros((v) => !v)}
                className="text-slate-500 hover:text-slate-300"
              >
                {verNumeros ? "Esconder números" : "Ver números"}
              </button>
            </div>
          )}

          {verNumeros && (
            <table className="mt-3 w-full text-left text-xs">
              <thead>
                <tr className="text-slate-500">
                  <th className="py-1 font-medium">Mês</th>
                  <th className="py-1 text-right font-medium">Recebido</th>
                </tr>
              </thead>
              <tbody>
                {serie.map((p) => (
                  <tr key={p.rotuloLongo} className="border-t border-slate-800/60">
                    <td className="py-1 text-slate-400">{p.rotuloLongo}</td>
                    <td className="py-1 text-right tabular-nums text-slate-200">{formatBRL(p.valor)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}

      {/* Entrou, saiu, sobrou. Lado a lado de propósito: faturamento sozinho
          engana, porque boa parte dele já tem dono antes de chegar. */}
      {dados?.finance && (
        <Card className="p-4">
          <div className="grid grid-cols-3 divide-x divide-slate-800">
            <div className="pr-3">
              <p className="text-xs text-slate-500">Entrou no mês</p>
              <p className="mt-1 text-lg font-semibold text-emerald-400">
                {formatBRL(dados.finance.month_in)}
              </p>
            </div>
            <div className="px-3">
              <p className="text-xs text-slate-500">Saiu</p>
              <p className="mt-1 text-lg font-semibold text-red-400">
                {formatBRL(dados.finance.month_out)}
              </p>
            </div>
            <div className="pl-3">
              <p className="text-xs text-slate-500">Sobrou</p>
              <p
                className={`mt-1 text-lg font-semibold ${
                  Number(dados.finance.month_left) < 0 ? "text-red-400" : "text-slate-100"
                }`}
              >
                {formatBRL(dados.finance.month_left)}
              </p>
            </div>
          </div>
          {Number(dados.finance.payable_pending) > 0 && (
            <p className="mt-3 border-t border-slate-800 pt-2.5 text-xs text-amber-400">
              {/* "Saiu" conta só despesa paga. A vencida e não paga ainda não
                  foi descontada, então o que sobrou é menor do que parece —
                  e é exatamente esse o tipo de número que não pode enganar. */}
              Faltam pagar {formatBRL(dados.finance.payable_pending)} em despesas já vencidas.
              Elas ainda <strong>não</strong> estão descontadas do que sobrou.
            </p>
          )}
        </Card>
      )}

      {dados?.finance && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Tile label="A receber" valor={formatBRL(dados.finance.receivable_pending)} />
          <Tile
            label="Vencido"
            valor={formatBRL(dados.finance.overdue_total)}
            alerta={Number(dados.finance.overdue_total) > 0}
            detalhe={dados.finance.overdue_count > 0 ? `${dados.finance.overdue_count} cobrança(s)` : undefined}
          />
          <Tile label="Mensalidades" valor={formatBRL(dados.finance.monthly_recurring)} detalhe="por mês" />
          {dados.customers && (
            <Tile
              label="Clientes"
              valor={String(dados.customers.total)}
              detalhe={`${dados.customers.recurring} recorrentes`}
            />
          )}
        </div>
      )}

      {dados?.projects && <FunilDeProjetos contagens={dados.projects} />}
      {dados?.projects_by_status && !dados.projects && (
        <FunilDeProjetos contagens={dados.projects_by_status} titulo="Meus projetos" />
      )}
    </div>
  )
}

function Tile({
  label,
  valor,
  detalhe,
  alerta,
}: {
  label: string
  valor: string
  detalhe?: string
  alerta?: boolean
}) {
  return (
    <Card className="p-3.5">
      <p className="text-xs font-medium text-slate-400">{label}</p>
      <p className={`mt-1 text-xl font-semibold ${alerta ? "text-red-400" : "text-slate-100"}`}>{valor}</p>
      {detalhe && <p className="mt-0.5 text-[11px] text-slate-500">{detalhe}</p>}
    </Card>
  )
}

/**
 * Quantos projetos há em cada etapa do fluxo.
 *
 * Barras numa cor só: a ordem das etapas já vem da posição na lista, então
 * pintar cada uma de um tom diferente gastaria o canal de cor repetindo o
 * que o comprimento da barra e a ordem da lista já dizem.
 */
function FunilDeProjetos({
  contagens,
  titulo = "Projetos por etapa",
}: {
  contagens: Record<string, number>
  titulo?: string
}) {
  const navigate = useNavigate()
  const etapas = ETAPAS_DO_FUNIL.map((etapa) => ({
    rotulo: etapa.rotulo,
    quantidade: etapa.status.reduce((soma, s) => soma + (contagens[s] ?? 0), 0),
  }))
  const maior = Math.max(...etapas.map((e) => e.quantidade), 1)
  const total = etapas.reduce((soma, e) => soma + e.quantidade, 0)

  return (
    <Card className="p-5">
      <div className="mb-4 flex items-center justify-between">
        <p className="text-sm font-medium text-slate-300">{titulo}</p>
        <button
          type="button"
          onClick={() => navigate(`${PAINEL}/projetos`)}
          className="text-xs text-indigo-400 hover:underline"
        >
          Ver todos →
        </button>
      </div>

      {total === 0 ? (
        <EmptyState message="Nenhum projeto ainda." />
      ) : (
        <ul className="space-y-2.5">
          {etapas.map((etapa) => (
            <li key={etapa.rotulo} className="flex items-center gap-3">
              <span className="w-24 shrink-0 text-xs text-slate-400 sm:w-40">{etapa.rotulo}</span>
              <div className="flex h-5 flex-1 items-center">
                <div
                  className="h-5 rounded-r-[4px] bg-[#3987e5] transition-[width] duration-300"
                  style={{ width: `${Math.max((etapa.quantidade / maior) * 100, etapa.quantidade > 0 ? 3 : 0)}%` }}
                  title={`${etapa.quantidade} projeto(s) em ${etapa.rotulo.toLowerCase()}`}
                />
                {/* Valor na ponta da barra: rótulo direto, sem precisar de eixo. */}
                <span className="ml-2 text-xs font-medium tabular-nums text-slate-300">{etapa.quantidade}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
