import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Repeat } from "lucide-react"
import { type FormEvent, useState } from "react"

import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Field,
  Input,
  Modal,
  PageHeader,
  Select,
  Spinner,
  StatusBadge,
  Table,
  Td,
  Th,
  Tr,
} from "../../components/ui"
import { api } from "../../lib/api"
import { formatBRL } from "../../lib/format"
import { extrairMensagemErro, useToast } from "../../lib/toast"
import type { Expense, PaginatedResponse, RecurringExpense } from "../../lib/types"

/** Categorias sugeridas — o campo aceita qualquer texto, mas a lista evita
 *  que a mesma despesa vire "Hospedagem", "hospedagem" e "Host" em três
 *  meses, e o relatório por categoria deixe de significar alguma coisa. */
const CATEGORIAS = [
  "Infraestrutura",
  "Software e licenças",
  "Domínio",
  "Taxas e tarifas",
  "Marketing",
  "Impostos",
  "Fornecedor",
  "Outros",
]

const ROTULO_DESPESA: Record<string, string> = {
  PENDING: "a pagar",
  PAID: "paga",
  OVERDUE: "vencida",
  CANCELLED: "cancelada",
}

function mesAtual(): string {
  const hoje = new Date()
  return `${hoje.getFullYear()}-${String(hoje.getMonth() + 1).padStart(2, "0")}`
}

/**
 * O que sai. Existe porque o painel mostrava só o que entra — e faturamento
 * não é lucro. Pra pessoa física isso pesa ainda mais: o que entra é renda
 * tributável, e despesa não registrada vira imposto pago a mais.
 */
export function ExpensesPage() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [mes, setMes] = useState(mesAtual())
  const [modalNova, setModalNova] = useState(false)
  const [modalFixa, setModalFixa] = useState(false)
  const [verFixas, setVerFixas] = useState(false)

  const { data, isLoading, isError } = useQuery({
    queryKey: ["expenses", mes],
    queryFn: async () => (await api.get<PaginatedResponse<Expense>>("/finance/expenses/")).data,
  })
  const { data: fixas } = useQuery({
    queryKey: ["recurring-expenses"],
    queryFn: async () =>
      (await api.get<PaginatedResponse<RecurringExpense>>("/finance/recurring-expenses/")).data,
  })

  const invalidar = () => {
    queryClient.invalidateQueries({ queryKey: ["expenses"] })
    queryClient.invalidateQueries({ queryKey: ["dashboard-summary"] })
  }

  const pagar = useMutation({
    mutationFn: (id: string) => api.post(`/finance/expenses/${id}/pay/`),
    onSuccess: () => {
      invalidar()
      toast.success("Despesa marcada como paga.")
    },
    onError: (e: unknown) => toast.error(extrairMensagemErro(e, "Não foi possível marcar como paga.")),
  })
  const cancelar = useMutation({
    mutationFn: (id: string) => api.post(`/finance/expenses/${id}/cancel/`),
    onSuccess: () => {
      invalidar()
      toast.success("Despesa cancelada.")
    },
    onError: (e: unknown) => toast.error(extrairMensagemErro(e, "Não foi possível cancelar.")),
  })

  // O backend não filtra por mês, então o recorte é aqui — a lista de um
  // negócio deste tamanho cabe inteira na resposta, e filtrar na tela evita
  // um parâmetro de API que ninguém mais usaria.
  const doMes = (data?.results ?? []).filter((d) => d.due_date.startsWith(mes))
  const totalDoMes = doMes
    .filter((d) => d.status !== "CANCELLED")
    .reduce((soma, d) => soma + Number(d.amount), 0)
  const pagoDoMes = doMes
    .filter((d) => d.status === "PAID")
    .reduce((soma, d) => soma + Number(d.amount), 0)

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Despesas"
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setModalFixa(true)}>
              <Repeat size={14} className="mr-1.5" />
              Nova despesa fixa
            </Button>
            <Button onClick={() => setModalNova(true)}>Nova despesa</Button>
          </div>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="w-full sm:w-44">
          <Input type="month" value={mes} onChange={(e) => setMes(e.target.value)} />
        </div>
        <p className="text-sm text-slate-400">
          Total do mês: <span className="font-medium text-slate-100">{formatBRL(totalDoMes)}</span>
          <span className="text-slate-600"> · </span>
          pago: <span className="font-medium text-slate-300">{formatBRL(pagoDoMes)}</span>
        </p>
      </div>

      {isLoading && <Spinner />}
      {isError && <ErrorState />}

      {data && doMes.length === 0 && (
        <Card>
          <EmptyState message="Nenhuma despesa neste mês." />
        </Card>
      )}

      {/* Celular: cartões. Numa tabela, "marcar como paga" cairia na última
          coluna, fora da borda — que é justamente o botão mais usado aqui. */}
      {doMes.length > 0 && (
        <div className="space-y-3 md:hidden">
          {doMes.map((despesa) => (
            <Card key={despesa.id} className="p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate font-medium text-slate-100">{despesa.description}</p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {despesa.category} · vence {despesa.due_date.split("-").reverse().join("/")}
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="font-semibold text-slate-100">{formatBRL(despesa.amount)}</p>
                  <div className="mt-1 flex justify-end">
                    <StatusBadge status={despesa.status} label={ROTULO_DESPESA[despesa.status]} />
                  </div>
                </div>
              </div>
              {despesa.status === "PENDING" && (
                <div className="mt-3 grid gap-2 border-t border-slate-800 pt-3">
                  <Button disabled={pagar.isPending} onClick={() => pagar.mutate(despesa.id)}>
                    Marcar como paga
                  </Button>
                  <Button variant="ghost" disabled={cancelar.isPending} onClick={() => cancelar.mutate(despesa.id)}>
                    Cancelar
                  </Button>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}

      {doMes.length > 0 && (
        <Card className="hidden md:block">
          <Table>
            <thead>
              <tr>
                <Th>Descrição</Th>
                <Th>Categoria</Th>
                <Th>Vencimento</Th>
                <Th>Valor</Th>
                <Th>Situação</Th>
                <Th>Ações</Th>
              </tr>
            </thead>
            <tbody>
              {doMes.map((despesa) => (
                <Tr key={despesa.id}>
                  <Td className="font-medium text-slate-100">{despesa.description}</Td>
                  <Td>{despesa.category}</Td>
                  <Td>{despesa.due_date.split("-").reverse().join("/")}</Td>
                  <Td>{formatBRL(despesa.amount)}</Td>
                  <Td>
                    <StatusBadge status={despesa.status} label={ROTULO_DESPESA[despesa.status]} />
                  </Td>
                  <Td>
                    {despesa.status === "PENDING" && (
                      <div className="flex gap-2">
                        <Button disabled={pagar.isPending} onClick={() => pagar.mutate(despesa.id)}>
                          Marcar como paga
                        </Button>
                        <Button variant="ghost" disabled={cancelar.isPending} onClick={() => cancelar.mutate(despesa.id)}>
                          Cancelar
                        </Button>
                      </div>
                    )}
                  </Td>
                </Tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}

      {fixas && fixas.results.length > 0 && (
        <Card className="mt-6 p-4">
          <button
            type="button"
            onClick={() => setVerFixas((v) => !v)}
            className="flex w-full items-center justify-between text-left"
          >
            <span className="text-sm font-medium text-slate-300">
              Despesas fixas ({fixas.results.length})
            </span>
            <span className="text-xs text-slate-500">{verFixas ? "esconder" : "ver"}</span>
          </button>
          {verFixas && (
            <ul className="mt-3 space-y-2 border-t border-slate-800 pt-3">
              {fixas.results.map((fixa) => (
                <li key={fixa.id} className="flex items-center justify-between gap-3 text-sm">
                  <div className="min-w-0">
                    <p className="truncate text-slate-200">{fixa.description}</p>
                    <p className="text-xs text-slate-500">
                      {fixa.category} · todo dia {fixa.due_day}
                      {fixa.status === "PAUSED" && " · pausada"}
                    </p>
                  </div>
                  <span className="shrink-0 font-medium text-slate-300">{formatBRL(fixa.amount)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {modalNova && <ModalDespesa onClose={() => setModalNova(false)} onPronto={invalidar} />}
      {modalFixa && (
        <ModalDespesaFixa
          onClose={() => setModalFixa(false)}
          onPronto={() => queryClient.invalidateQueries({ queryKey: ["recurring-expenses"] })}
        />
      )}
    </div>
  )
}

function ModalDespesa({ onClose, onPronto }: { onClose: () => void; onPronto: () => void }) {
  const toast = useToast()
  const [descricao, setDescricao] = useState("")
  const [categoria, setCategoria] = useState(CATEGORIAS[0])
  const [valor, setValor] = useState("")
  const [vencimento, setVencimento] = useState(new Date().toISOString().slice(0, 10))
  const [erro, setErro] = useState<string | null>(null)

  const salvar = useMutation({
    mutationFn: () =>
      api.post("/finance/expenses/", {
        description: descricao,
        category: categoria,
        amount: valor,
        due_date: vencimento,
      }),
    onSuccess: () => {
      onPronto()
      toast.success("Despesa lançada.")
      onClose()
    },
    onError: (e: unknown) => setErro(extrairMensagemErro(e, "Não foi possível lançar a despesa.")),
  })

  return (
    <Modal title="Nova despesa" onClose={onClose}>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault()
          setErro(null)
          salvar.mutate()
        }}
        className="space-y-4"
      >
        <Field label="O que foi">
          <Input value={descricao} onChange={(e) => setDescricao(e.target.value)} placeholder="Hospedagem Railway" required />
        </Field>
        <Field label="Categoria">
          <Select value={categoria} onChange={(e) => setCategoria(e.target.value)}>
            {CATEGORIAS.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Valor (R$)">
          <Input type="number" step="0.01" min="0.01" value={valor} onChange={(e) => setValor(e.target.value)} required />
        </Field>
        <Field label="Vencimento">
          <Input type="date" value={vencimento} onChange={(e) => setVencimento(e.target.value)} required />
        </Field>

        {erro && <p className="text-sm text-red-400">{erro}</p>}

        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={salvar.isPending}>
            {salvar.isPending ? "Salvando…" : "Lançar despesa"}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function ModalDespesaFixa({ onClose, onPronto }: { onClose: () => void; onPronto: () => void }) {
  const toast = useToast()
  const [descricao, setDescricao] = useState("")
  const [categoria, setCategoria] = useState(CATEGORIAS[0])
  const [valor, setValor] = useState("")
  const [dia, setDia] = useState("10")
  const [erro, setErro] = useState<string | null>(null)

  const salvar = useMutation({
    mutationFn: () =>
      api.post("/finance/recurring-expenses/", {
        description: descricao,
        category: categoria,
        amount: valor,
        due_day: Number(dia),
      }),
    onSuccess: () => {
      onPronto()
      toast.success("Despesa fixa cadastrada. Ela vai aparecer sozinha todo mês.")
      onClose()
    },
    onError: (e: unknown) => setErro(extrairMensagemErro(e, "Não foi possível salvar.")),
  })

  return (
    <Modal title="Nova despesa fixa" onClose={onClose}>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault()
          setErro(null)
          salvar.mutate()
        }}
        className="space-y-4"
      >
        <p className="rounded-lg bg-slate-800/60 px-3 py-2 text-xs leading-relaxed text-slate-400">
          Cadastre uma vez e ela é lançada sozinha todo mês, no dia que você escolher — hospedagem,
          domínio, internet. Mudar o valor aqui vale para os próximos meses; o que já foi lançado
          não muda.
        </p>

        <Field label="O que é">
          <Input value={descricao} onChange={(e) => setDescricao(e.target.value)} placeholder="Railway" required />
        </Field>
        <Field label="Categoria">
          <Select value={categoria} onChange={(e) => setCategoria(e.target.value)}>
            {CATEGORIAS.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Valor por mês (R$)">
          <Input type="number" step="0.01" min="0.01" value={valor} onChange={(e) => setValor(e.target.value)} required />
        </Field>
        <Field label="Vence todo dia">
          {/* 1 a 28: acima disso a despesa sumiria em fevereiro. */}
          <Input type="number" min="1" max="28" value={dia} onChange={(e) => setDia(e.target.value)} required />
        </Field>

        {erro && <p className="text-sm text-red-400">{erro}</p>}

        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={salvar.isPending}>
            {salvar.isPending ? "Salvando…" : "Cadastrar"}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
