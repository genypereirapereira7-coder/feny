import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { type FormEvent, useState } from "react"
import { useNavigate } from "react-router-dom"
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Field,
  Modal,
  PageHeader,
  Select,
  Spinner,
  ROTULO_POR_STATUS,
  ROTULO_TIPO_COBRANCA,
  StatusBadge,
  Table,
  Th,
  Td,
  Tr,
} from "../../components/ui"
import { api } from "../../lib/api"
import { useAuth } from "../../lib/auth"
import { formatBRL } from "../../lib/format"
import { extrairMensagemErro, useToast } from "../../lib/toast"
import { useLookup } from "../../lib/useLookup"
import type { Charge, ChargeStatus, Customer, PaginatedResponse, Project } from "../../lib/types"

const TODOS_STATUS: ChargeStatus[] = ["PENDING", "PROCESSING", "PAID", "OVERDUE", "CANCELLED", "FAILED"]

export function ChargesPage() {
  const { user } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [modalGerar, setModalGerar] = useState(false)
  const [filtroStatus, setFiltroStatus] = useState("")
  const [filtroCliente, setFiltroCliente] = useState("")

  // Não existe "confirmar pagamento" nesta tela de propósito. Quem confirma
  // é o Mercado Pago: o aviso dele marca a cobrança como paga sozinho, e o
  // botão "Conferir pagamentos" cobre o caso do aviso não chegar. Um botão de
  // confirmar à mão aqui só serviria pra alguém marcar como pago o que não
  // foi — e pra criar um pagamento com identificador inventado, que brigaria
  // com o do Mercado Pago quando ele chegasse de verdade.
  //
  // ChargePermission no backend: só ADMIN/FINANCE agem — MANAGER só vê (§9).
  const podeGerenciar = user && ["ADMIN", "FINANCE"].includes(user.role)

  const { data, isLoading, isError } = useQuery({
    queryKey: ["charges", filtroStatus, filtroCliente],
    queryFn: async () =>
      (
        await api.get<PaginatedResponse<Charge>>("/finance/charges/", {
          params: { status: filtroStatus || undefined, customer: filtroCliente || undefined },
        })
      ).data,
  })
  const { data: clientes } = useLookup<Customer>("customers", "/customers/", (c) => c.legal_name)

  const reenviarComprovante = useMutation({
    mutationFn: (id: string) => api.post(`/finance/charges/${id}/reenviar-comprovante/`),
    onSuccess: () => toast.success("Comprovante enviado no WhatsApp do cliente."),
    onError: (erro: unknown) => toast.error(extrairMensagemErro(erro, "Não foi possível enviar o comprovante.")),
  })
  const cancelar = useMutation({
    mutationFn: (id: string) => api.post(`/finance/charges/${id}/cancel/`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["charges"] })
      toast.success("Cobrança cancelada.")
    },
    onError: (erro: unknown) => toast.error(extrairMensagemErro(erro, "Não foi possível cancelar a cobrança.")),
  })
  // Um botão só: `send_charge_whatsapp` no backend já emite no Mercado Pago
  // quando falta link (ou quando o guardado está velho) e só então manda. Um
  // botão separado de "emitir" obrigava a lembrar de dois passos na ordem
  // certa pra fazer uma coisa só — e cobrança emitida e não enviada não
  // cobra ninguém.
  const enviar = useMutation({
    mutationFn: (id: string) => api.post(`/finance/charges/${id}/send-whatsapp/`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["charges"] })
      toast.success("Cobrança enviada no WhatsApp do cliente.")
    },
    onError: (erro: unknown) => toast.error(extrairMensagemErro(erro, "Não foi possível enviar a cobrança.")),
  })

  // Rede de segurança do webhook do Mercado Pago: quando o aviso não chega, a
  // cobrança fica "aguardando pagamento" mesmo já paga. Este botão pergunta
  // direto ao Mercado Pago em vez de esperar a conferência automática da noite.
  const conferir = useMutation({
    mutationFn: async () =>
      (
        await api.post<{ conferidas: number; confirmadas: number; erros: string[] }>(
          "/finance/charges/conferir-pagamentos/",
        )
      ).data,
    onSuccess: (resultado) => {
      queryClient.invalidateQueries({ queryKey: ["charges"] })
      if (resultado.confirmadas > 0) {
        toast.success(`${resultado.confirmadas} cobrança(s) confirmada(s) como paga(s).`)
      } else if (resultado.erros.length > 0) {
        // "Não consegui perguntar" não é a mesma coisa que "ninguém pagou".
        // Mostrar o motivo do Mercado Pago evita ficar no escuro achando que
        // o cliente não pagou quando na verdade a consulta falhou.
        toast.error(`Não consegui falar com o Mercado Pago: ${resultado.erros[0]}`)
      } else {
        toast.success(`Conferi ${resultado.conferidas} cobrança(s) — nenhum pagamento novo no Mercado Pago.`)
      }
    },
    onError: (erro: unknown) => toast.error(extrairMensagemErro(erro, "Não foi possível conferir agora.")),
  })

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="Contas a receber"
        actions={
          podeGerenciar && (
            <div className="flex gap-2">
              <Button variant="secondary" disabled={conferir.isPending} onClick={() => conferir.mutate()}>
                {conferir.isPending ? "Conferindo…" : "Conferir pagamentos"}
              </Button>
              <Button onClick={() => setModalGerar(true)}>Gerar cobrança</Button>
            </div>
          )
        }
      />

      <div className="mb-4 flex flex-wrap gap-3">
        <div className="min-w-0 flex-1 sm:w-44 sm:flex-none">
          <Select value={filtroStatus} onChange={(e) => setFiltroStatus(e.target.value)}>
            <option value="">Todos os status</option>
            {TODOS_STATUS.map((status) => (
              <option key={status} value={status}>
                {ROTULO_POR_STATUS[status]}
              </option>
            ))}
          </Select>
        </div>
        <div className="min-w-0 flex-1 sm:w-56 sm:flex-none">
          <Select value={filtroCliente} onChange={(e) => setFiltroCliente(e.target.value)}>
            <option value="">Todos os clientes</option>
            {clientes &&
              Object.entries(clientes).map(([id, nome]) => (
                <option key={id} value={id}>
                  {nome}
                </option>
              ))}
          </Select>
        </div>
      </div>

      {isLoading && <Spinner />}
      {isError && <ErrorState />}

      {data && data.results.length === 0 && (
        <Card>
          <EmptyState message="Nenhuma cobrança ainda." />
        </Card>
      )}

      {/* No celular, cartões. A tabela empurrava as ações pra última coluna,
          fora da tela: os botões existiam, apareciam na rolagem lateral, e
          ainda assim eram quase impossíveis de acertar com o dedo. Aqui cada
          cobrança é um bloco e os botões ocupam a largura toda. */}
      {data && data.results.length > 0 && (
        <div className="space-y-3 md:hidden">
          {data.results.map((cobranca) => (
            <Card key={cobranca.id} className="p-4">
              <button
                type="button"
                onClick={() => navigate(`/financeiro/cobrancas/${cobranca.id}`)}
                className="flex w-full items-start justify-between gap-3 text-left"
              >
                <div className="min-w-0">
                  <p className="truncate font-medium text-slate-100">
                    {clientes?.[cobranca.customer] ?? cobranca.customer}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {ROTULO_TIPO_COBRANCA[cobranca.charge_type]} · vence {cobranca.due_date}
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="font-semibold text-slate-100">{formatBRL(cobranca.amount)}</p>
                  <div className="mt-1 flex justify-end">
                    <StatusBadge status={cobranca.status} />
                  </div>
                </div>
              </button>

              {podeGerenciar && cobranca.status === "PENDING" && (
                <div className="mt-3 grid gap-2 border-t border-slate-800 pt-3">
                  <Button disabled={enviar.isPending} onClick={() => enviar.mutate(cobranca.id)}>
                    {enviar.isPending ? "Enviando…" : "Enviar cobrança no WhatsApp"}
                  </Button>
                  <Button variant="ghost" disabled={cancelar.isPending} onClick={() => cancelar.mutate(cobranca.id)}>
                    Cancelar
                  </Button>
                </div>
              )}

              {cobranca.status === "PAID" && cobranca.receipt_url && (
                <div className="mt-3 grid gap-2 border-t border-slate-800 pt-3">
                  <a
                    href={`${cobranca.receipt_url}?imprimir=1`}
                    target="_blank"
                    rel="noreferrer"
                    className="flex min-h-11 items-center justify-center rounded-md border border-slate-700 text-sm text-slate-200 active:scale-[0.97]"
                  >
                    Ver comprovante
                  </a>
                  <Button
                    variant="ghost"
                    disabled={reenviarComprovante.isPending}
                    onClick={() => reenviarComprovante.mutate(cobranca.id)}
                  >
                    Reenviar comprovante no WhatsApp
                  </Button>
                </div>
              )}

              {cobranca.status !== "PAID" && cobranca.payment_link && (
                <a
                  href={cobranca.payment_link}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-3 block text-center text-sm text-indigo-400"
                >
                  Abrir link de pagamento
                </a>
              )}
            </Card>
          ))}
        </div>
      )}

      {/* No desktop, a tabela: com espaço horizontal sobrando, ela compara
          muitas cobranças de uma vez melhor do que cartões empilhados. */}
      {data && data.results.length > 0 && (
        <Card className="hidden md:block">
          <Table>
              <thead>
                <tr>
                  <Th>Cliente</Th>
                  <Th>Tipo</Th>
                  <Th>Valor</Th>
                  <Th>Vencimento</Th>
                  <Th>Status</Th>
                  <Th>Ações</Th>
                </tr>
              </thead>
              <tbody>
                {data.results.map((cobranca) => (
                  <Tr key={cobranca.id}>
                    <Td
                      className="cursor-pointer font-medium text-slate-100"
                      onClick={() => navigate(`/financeiro/cobrancas/${cobranca.id}`)}
                    >
                      {clientes?.[cobranca.customer] ?? cobranca.customer}
                    </Td>
                    <Td>{ROTULO_TIPO_COBRANCA[cobranca.charge_type]}</Td>
                    <Td>{formatBRL(cobranca.amount)}</Td>
                    <Td>{cobranca.due_date}</Td>
                    <Td>
                      <StatusBadge status={cobranca.status} />
                    </Td>
                    <Td>
                      {podeGerenciar && cobranca.status === "PENDING" && (
                        <div className="flex flex-wrap gap-2">
                          <Button disabled={enviar.isPending} onClick={() => enviar.mutate(cobranca.id)}>
                            {enviar.isPending ? "Enviando…" : "Enviar no WhatsApp"}
                          </Button>
                          <Button variant="ghost" disabled={cancelar.isPending} onClick={() => cancelar.mutate(cobranca.id)}>
                            Cancelar
                          </Button>
                        </div>
                      )}
                      {cobranca.status === "PAID" && cobranca.receipt_url && (
                        <div className="flex flex-wrap gap-2">
                          <a
                            href={`${cobranca.receipt_url}?imprimir=1`}
                            target="_blank"
                            rel="noreferrer"
                            className="rounded-md border border-slate-700 px-3 py-1.5 text-sm text-slate-200 hover:bg-slate-800"
                          >
                            Ver comprovante
                          </a>
                          <Button
                            variant="ghost"
                            disabled={reenviarComprovante.isPending}
                            onClick={() => reenviarComprovante.mutate(cobranca.id)}
                          >
                            Reenviar comprovante
                          </Button>
                        </div>
                      )}
                      {cobranca.status !== "PAID" && cobranca.payment_link && (
                        <a
                          href={cobranca.payment_link}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-1 block text-xs text-indigo-400 hover:underline"
                        >
                          Link de pagamento
                        </a>
                      )}
                    </Td>
                  </Tr>
                ))}
              </tbody>
          </Table>
        </Card>
      )}

      {modalGerar && <GerarCobrancaModal onClose={() => setModalGerar(false)} />}
    </div>
  )
}

function GerarCobrancaModal({ onClose }: { onClose: () => void }) {
  const queryClient = useQueryClient()
  const { data: projetos } = useQuery({
    queryKey: ["projects", "for-charge"],
    queryFn: async () => (await api.get<PaginatedResponse<Project>>("/projects/")).data,
  })
  const [project, setProject] = useState("")
  const [tipo, setTipo] = useState<"create-initial" | "create-final">("create-initial")
  const [erro, setErro] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: () => api.post(`/finance/charges/${tipo}/`, { project }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["charges"] })
      onClose()
    },
    onError: (erroRequisicao: unknown) => {
      const dados = (erroRequisicao as { response?: { data?: Record<string, unknown> } })?.response?.data
      const detail = dados && "detail" in dados ? String(dados.detail) : undefined
      setErro(detail ?? "Não foi possível gerar a cobrança — confira se o projeto está na etapa certa.")
    },
  })

  return (
    <Modal title="Gerar cobrança" onClose={onClose}>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault()
          setErro(null)
          mutation.mutate()
        }}
        className="space-y-3"
      >
        <Field label="Tipo">
          <Select value={tipo} onChange={(e) => setTipo(e.target.value as typeof tipo)}>
            <option value="create-initial">Sinal (30%) — projeto recém aprovado</option>
            <option value="create-final">Saldo (70%) — projeto aceito pelo cliente</option>
          </Select>
        </Field>
        <Field label="Projeto">
          <Select value={project} onChange={(e) => setProject(e.target.value)} required>
            <option value="">Selecione…</option>
            {projetos?.results.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </Select>
        </Field>

        {erro && <p className="text-sm text-red-400">{erro}</p>}

        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={mutation.isPending}>
            {mutation.isPending ? "Gerando…" : "Gerar cobrança"}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
