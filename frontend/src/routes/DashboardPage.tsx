import { useQuery } from "@tanstack/react-query"
import { StatCard, StatusBreakdown } from "../components/StatCard"
import { api } from "../lib/api"
import { formatBRL } from "../lib/format"
import type { DashboardSummary } from "../lib/types"

export function DashboardPage() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: async () => (await api.get<DashboardSummary>("/dashboard/summary/")).data,
  })

  if (isLoading) return <p className="text-sm text-slate-500">Carregando…</p>
  if (isError || !data) return <p className="text-sm text-red-400">Não foi possível carregar o dashboard.</p>

  const semNadaAinda = !data.finance && !data.projects && !data.projects_by_status && !data.customers

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <h1 className="text-xl font-semibold text-slate-100">Dashboard</h1>

      {semNadaAinda && <p className="text-sm text-slate-500">Nenhuma informação disponível pro seu papel ainda.</p>}

      {data.finance && (
        <section>
          <h2 className="mb-3 text-sm font-semibold text-slate-500 uppercase tracking-wide">Financeiro</h2>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <StatCard label="Mensalidades ativas" value={formatBRL(data.finance.monthly_recurring)} />
            <StatCard label="A receber" value={formatBRL(data.finance.receivable_pending)} />
            <StatCard label="Vencido" value={formatBRL(data.finance.overdue_total)} />
            <StatCard label="Qtd. vencida" value={data.finance.overdue_count} />
          </div>
        </section>
      )}

      {data.customers && (
        <section>
          <h2 className="mb-3 text-sm font-semibold text-slate-500 uppercase tracking-wide">Clientes</h2>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <StatCard label="Total" value={data.customers.total} />
            <StatCard label="Recorrentes" value={data.customers.recurring} />
            <StatCard label="Fixos" value={data.customers.fixed} />
            <StatCard label="Novos no mês" value={data.customers.new_this_month} />
          </div>
        </section>
      )}

      {data.projects && (
        <section className="grid gap-4 sm:grid-cols-2">
          <StatusBreakdown title="Projetos" counts={data.projects} />
        </section>
      )}

      {data.projects_by_status && (
        <section>
          <StatusBreakdown title="Meus projetos" counts={data.projects_by_status} />
        </section>
      )}
    </div>
  )
}
