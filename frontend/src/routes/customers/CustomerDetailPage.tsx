import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ArrowLeft } from "lucide-react"
import { type FormEvent, useState } from "react"
import { useNavigate, useParams } from "react-router-dom"
import { PAINEL } from "../../lib/rotas"
import { PainelContrato } from "../../components/PainelContrato"
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Field,
  Input,
  Modal,
  ROTULO_TIPO_COBRANCA,
  Select,
  Spinner,
  StatusBadge,
  Table,
  Td,
  Th,
  Tr,
} from "../../components/ui"
import { CampoTelefone } from "../../components/CampoTelefone"
import { api } from "../../lib/api"
import { useAuth } from "../../lib/auth"
import { formatBRL } from "../../lib/format"
import { extrairMensagemErro, useToast } from "../../lib/toast"
import type { BillingType, Charge, Customer, CustomerContact, PaginatedResponse, Project, ProjectType, RecurrenceType } from "../../lib/types"

const RAZAO_KIND: Record<string, string> = { INDIVIDUAL: "Pessoa física", COMPANY: "Pessoa jurídica" }
type Aba = "resumo" | "projetos" | "financeiro" | "contrato"

export function CustomerDetailPage() {
  const { id } = useParams<{ id: string }>()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [aba, setAba] = useState<Aba>("resumo")
  const [editando, setEditando] = useState(false)
  const queryClient = useQueryClient()
  const toast = useToast()

  // Apagar é definitivo: só sai daqui com confirmação, e o backend ainda
  // recusa se houver cobrança/projeto ligado (aí a saída é desativar).
  const apagar = useMutation({
    mutationFn: async () => {
      try {
        return await api.delete(`/customers/${id}/`)
      } catch (erro) {
        const dados = (erro as { response?: { data?: { pode_forcar?: boolean } } })?.response?.data
        if (
          dados?.pode_forcar &&
          window.confirm(
            "Este cliente tem cobranças registradas.\n\nExcluir o cliente E todo o histórico de cobrança dele? Isso não tem volta.",
          )
        ) {
          return await api.delete(`/customers/${id}/?force=true`)
        }
        throw erro
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customers"] })
      toast.success("Cliente apagado.")
      navigate(`${PAINEL}/clientes`)
    },
    onError: (e) => toast.error(extrairMensagemErro(e, "Não foi possível apagar o cliente.")),
  })

  const { data: cliente, isLoading, isError } = useQuery({
    queryKey: ["customer", id],
    queryFn: async () => (await api.get<Customer>(`/customers/${id}/`)).data,
  })

  // Financeiro é ChargePermission no backend: só ADMIN/MANAGER/FINANCE veem
  // — nem oferece a aba pra quem bateria 403 (§47).
  const vePainelFinanceiro = user && ["ADMIN", "MANAGER", "FINANCE"].includes(user.role)

  if (isLoading) return <Spinner />
  if (isError || !cliente) return <ErrorState message="Não foi possível carregar este cliente." />

  const abas: { id: Aba; label: string }[] = [
    { id: "resumo", label: "Resumo" },
    { id: "projetos", label: "Projetos" },
    ...(vePainelFinanceiro ? ([{ id: "financeiro", label: "Financeiro" }] as const) : []),
    { id: "contrato", label: "Contrato" },
  ]

  return (
    <div className="mx-auto max-w-5xl">
      <button
        type="button"
        onClick={() => navigate(`${PAINEL}/clientes`)}
        className="mb-4 flex items-center gap-1 text-sm text-slate-400 hover:text-slate-200"
      >
        <ArrowLeft size={14} /> Clientes
      </button>

      <div className="mb-6 flex items-start justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">{cliente.legal_name}</h1>
          <p className="mt-1 font-mono text-sm text-slate-500">{cliente.document}</p>
        </div>
        <div className="flex items-center gap-3">
          <span className="rounded-full bg-slate-800 px-3 py-1 text-xs font-medium text-slate-300">
            {RAZAO_KIND[cliente.kind]}
          </span>
          <Button variant="secondary" onClick={() => setEditando(true)}>
            Editar
          </Button>
          <Button
            variant="ghost"
            disabled={apagar.isPending}
            onClick={() => {
              if (window.confirm(`Apagar o cliente "${cliente.legal_name}"? Isso não tem volta.`)) apagar.mutate()
            }}
          >
            {apagar.isPending ? "Apagando…" : "Apagar"}
          </Button>
        </div>
      </div>

      <div className="rolagem-suave mb-6 flex gap-1 overflow-x-auto border-b border-slate-800">
        {abas.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setAba(item.id)}
            className={`shrink-0 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium ${
              aba === item.id
                ? "border-indigo-500 text-slate-100"
                : "border-transparent text-slate-500 hover:text-slate-300"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {aba === "resumo" && <AbaResumo cliente={cliente} />}
      {aba === "projetos" && <AbaProjetos customerId={cliente.id} />}
      {aba === "financeiro" && vePainelFinanceiro && <AbaFinanceiro cliente={cliente} />}
      {aba === "contrato" && <PainelContrato customerId={cliente.id} />}

      {editando && <EditarClienteModal cliente={cliente} onClose={() => setEditando(false)} />}
    </div>
  )
}

function EditarClienteModal({ cliente, onClose }: { cliente: Customer; onClose: () => void }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [legalName, setLegalName] = useState(cliente.legal_name)
  const [email, setEmail] = useState(cliente.email)
  const [phone, setPhone] = useState(cliente.phone)
  const [billingType, setBillingType] = useState<BillingType>(cliente.billing_type)
  const [projectType, setProjectType] = useState<ProjectType | "">(cliente.project_type)
  const [projectNotes, setProjectNotes] = useState(cliente.project_notes)
  const [recurringAmount, setRecurringAmount] = useState(cliente.recurring?.amount ?? "")
  const [recurringDueDate, setRecurringDueDate] = useState(cliente.recurring?.next_billing_date ?? "")
  const [recurrenceType, setRecurrenceType] = useState<RecurrenceType>(cliente.recurring?.recurrence_type ?? "SITE_SYSTEM")
  const [fixedTotalAmount, setFixedTotalAmount] = useState("")
  const [erro, setErro] = useState<string | null>(null)

  const mutation = useMutation({
    // Não manda o documento: o CPF é travado na edição (o backend ignora de
    // qualquer jeito, mas nem enviar deixa a intenção clara).
    mutationFn: () =>
      api.patch(`/customers/${cliente.id}/`, {
        legal_name: legalName,
        email,
        phone,
        billing_type: billingType,
        ...(billingType === "RECURRING"
          ? {
              recurring_amount: recurringAmount,
              recurring_due_date: recurringDueDate,
              recurrence_type: recurrenceType,
            }
          : {}),
        ...(billingType === "FIXED" && fixedTotalAmount
          ? { fixed_total_amount: fixedTotalAmount }
          : {}),
        project_type: projectType,
        project_notes: projectNotes,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customer", cliente.id] })
      queryClient.invalidateQueries({ queryKey: ["customers"] })
      // Editar pode definir o tipo do projeto e criar o Projeto na hora —
      // derruba o cache da lista pra ele aparecer na aba Projetos.
      queryClient.invalidateQueries({ queryKey: ["projects"] })
      toast.success("Cliente atualizado.")
      onClose()
    },
    onError: (e) => setErro(extrairMensagemErro(e, "Não foi possível salvar o cliente.")),
  })

  const enviar = (evento: FormEvent) => {
    evento.preventDefault()
    setErro(null)
    mutation.mutate()
  }

  return (
    <Modal title="Editar cliente" onClose={onClose}>
      <form onSubmit={enviar} className="space-y-4">
        <Field label="Como o cliente paga">
          <Select value={billingType} onChange={(e) => setBillingType(e.target.value as BillingType)}>
            <option value="FIXED">Fixo — comprou o sistema (30% + 70%)</option>
            <option value="RECURRING">Recorrente — paga mensalmente</option>
          </Select>
        </Field>
        {/* Sair de recorrente encerra a mensalidade de vez. Avisar antes de
            salvar, porque depois de cancelada não dá pra reativar — só criar
            outra. */}
        {cliente.billing_type === "RECURRING" && billingType === "FIXED" && cliente.recurring && (
          <p className="rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-400">
            Ao salvar, a mensalidade deste cliente será <strong>encerrada</strong> e ele deixa de ser cobrado
            todo mês. Se a ideia é só dar uma pausa, use <strong>Desativar cobrança</strong> em vez disso.
          </p>
        )}
        {billingType === "RECURRING" && (
          <div className="space-y-4 rounded-lg border border-slate-800 bg-slate-900/40 p-4">
            <Field label="Valor da mensalidade (R$)">
              <Input type="number" step="0.01" min="0" value={recurringAmount} onChange={(e) => setRecurringAmount(e.target.value)} placeholder="250.00" />
            </Field>
            <Field label="Próximo vencimento">
              <Input type="date" value={recurringDueDate} onChange={(e) => setRecurringDueDate(e.target.value)} />
            </Field>
            <Field label="Tipo da recorrência">
              <Select value={recurrenceType} onChange={(e) => setRecurrenceType(e.target.value as RecurrenceType)}>
                <option value="SITE_SYSTEM">Site / Sistema</option>
                <option value="MAINTENANCE">Manutenção</option>
              </Select>
            </Field>
          </div>
        )}
        {billingType === "FIXED" && (
          <Field label="Valor total do projeto (gera as cobranças 30% + 70%)">
            <Input
              type="number"
              step="0.01"
              min="0"
              value={fixedTotalAmount}
              onChange={(e) => setFixedTotalAmount(e.target.value)}
              placeholder="Preencha só se ainda não houver cobranças"
            />
          </Field>
        )}
        <Field label="Nome / Razão social">
          <Input value={legalName} onChange={(e) => setLegalName(e.target.value)} required />
        </Field>
        <Field label={cliente.kind === "INDIVIDUAL" ? "CPF (não editável)" : "CNPJ (não editável)"}>
          {/* CPF travado de propósito: é a identidade do cliente. */}
          <Input value={cliente.document} disabled />
        </Field>
        <Field label="E-mail">
          <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <CampoTelefone valor={phone} aoMudar={setPhone} />
        <Field label="Projeto (opcional)">
          <Select value={projectType} onChange={(e) => setProjectType(e.target.value as ProjectType | "")}>
            <option value="">Sem projeto por enquanto</option>
            <option value="WEBSITE">Site / Landing page</option>
            <option value="SYSTEM">Sistema sob medida</option>
            <option value="AUTOMATION">Automação</option>
            <option value="PWA">PWA</option>
            <option value="APP">Aplicativo</option>
            <option value="SAAS">SaaS</option>
            <option value="OTHER">Outro</option>
          </Select>
        </Field>
        <Field label="Detalhes do projeto (opcional)">
          <Input value={projectNotes} onChange={(e) => setProjectNotes(e.target.value)} placeholder="Ex.: site institucional para clínica" />
        </Field>

        {erro && <p className="text-sm text-red-400">{erro}</p>}

        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={mutation.isPending}>
            {mutation.isPending ? "Salvando…" : "Salvar alterações"}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function AbaResumo({ cliente }: { cliente: Customer }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [modalContato, setModalContato] = useState(false)

  const excluirContato = useMutation({
    mutationFn: (contatoId: string) => api.delete(`/customer-contacts/${contatoId}/`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customer", cliente.id] })
      toast.success("Contato removido.")
    },
    onError: (erro: unknown) => toast.error(extrairMensagemErro(erro, "Não foi possível remover o contato.")),
  })

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Card className="space-y-3 p-4">
        <p className="text-sm font-medium text-slate-300">Dados de contato</p>
        <dl className="space-y-2 text-sm">
          <div className="flex justify-between">
            <dt className="text-slate-500">E-mail</dt>
            <dd className="text-slate-200">{cliente.email || "—"}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-slate-500">Telefone</dt>
            <dd className="text-slate-200">{cliente.phone || "—"}</dd>
          </div>
          {/* O cliente escolhe Pix, boleto ou cartão na própria tela de
              pagamento, então o cadastro não guarda mais essa preferência —
              mostrar uma aqui seria informação inventada. */}
          <div className="flex justify-between">
            <dt className="text-slate-500">Forma de pagamento</dt>
            <dd className="text-slate-200">O cliente escolhe no link</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-slate-500">Cliente desde</dt>
            <dd className="text-slate-200">{new Date(cliente.created_at).toLocaleDateString("pt-BR")}</dd>
          </div>
        </dl>
      </Card>

      <Card className="p-4">
        <div className="mb-3 flex items-center justify-between">
          <p className="text-sm font-medium text-slate-300">Responsáveis / contatos</p>
          <Button variant="secondary" onClick={() => setModalContato(true)}>
            Adicionar
          </Button>
        </div>
        {cliente.contacts.length === 0 ? (
          <p className="text-sm text-slate-500">Nenhum contato cadastrado.</p>
        ) : (
          <ul className="space-y-2">
            {cliente.contacts.map((contato: CustomerContact) => (
              <li key={contato.id} className="flex items-center justify-between rounded-md border border-slate-800 px-3 py-2 text-sm">
                <div>
                  <p className="text-slate-200">{contato.name}</p>
                  <p className="text-xs text-slate-500">
                    {[contato.role, contato.email, contato.phone].filter(Boolean).join(" · ") || "—"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => excluirContato.mutate(contato.id)}
                  className="text-xs text-red-400 hover:underline"
                >
                  Remover
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {modalContato && <NovoContatoModal customerId={cliente.id} onClose={() => setModalContato(false)} />}
    </div>
  )
}

function NovoContatoModal({ customerId, onClose }: { customerId: string; onClose: () => void }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [name, setName] = useState("")
  const [role, setRole] = useState("")
  const [email, setEmail] = useState("")
  const [phone, setPhone] = useState("")
  const [erro, setErro] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: () => api.post("/customer-contacts/", { customer: customerId, name, role, email, phone }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["customer", customerId] })
      toast.success("Contato adicionado.")
      onClose()
    },
    onError: (erro: unknown) => setErro(extrairMensagemErro(erro, "Não foi possível adicionar o contato.")),
  })

  return (
    <Modal title="Novo contato" onClose={onClose}>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault()
          setErro(null)
          mutation.mutate()
        }}
        className="space-y-3"
      >
        <Field label="Nome">
          <Input value={name} onChange={(e) => setName(e.target.value)} required />
        </Field>
        <Field label="Cargo (opcional)">
          <Input value={role} onChange={(e) => setRole(e.target.value)} />
        </Field>
        <Field label="E-mail (opcional)">
          <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Telefone (opcional)">
          <Input value={phone} onChange={(e) => setPhone(e.target.value)} />
        </Field>

        {erro && <p className="text-sm text-red-400">{erro}</p>}

        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={mutation.isPending}>
            {mutation.isPending ? "Salvando…" : "Adicionar"}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function AbaProjetos({ customerId }: { customerId: string }) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["projects"],
    queryFn: async () => (await api.get<PaginatedResponse<Project>>("/projects/")).data,
  })

  if (isLoading) return <Spinner />
  if (isError) return <ErrorState />

  const projetos = data?.results.filter((p) => p.customer === customerId) ?? []

  return (
    <Card>
      {projetos.length === 0 ? (
        <EmptyState message="Nenhum projeto relacionado a este cliente." />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Projeto</Th>
              <Th>Valor</Th>
              <Th>Status</Th>
            </tr>
          </thead>
          <tbody>
            {projetos.map((projeto) => (
              <Tr key={projeto.id}>
                <Td className="font-medium text-slate-100">{projeto.name}</Td>
                <Td>{formatBRL(projeto.amount)}</Td>
                <Td>
                  <StatusBadge status={projeto.status} />
                </Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      )}
    </Card>
  )
}

/**
 * Desliga a régua de cobrança deste cliente.
 *
 * Existe pra dois casos reais: negociação em andamento (mandar cobrança
 * automática no meio de uma conversa sobre prazo é constrangedor) e cliente
 * que é amigo. Sem esta saída, a única alternativa seria desligar os
 * lembretes de todo mundo.
 */
function InterruptorDeLembretes({ cliente }: { cliente: Customer }) {
  const queryClient = useQueryClient()
  const toast = useToast()

  const alternar = useMutation({
    mutationFn: (pausar: boolean) => api.patch(`/customers/${cliente.id}/`, { reminders_paused: pausar }),
    onSuccess: (_resposta, pausar) => {
      queryClient.invalidateQueries({ queryKey: ["customer", cliente.id] })
      toast.success(pausar ? "Lembretes pausados para este cliente." : "Lembretes reativados.")
    },
    onError: (e: unknown) => toast.error(extrairMensagemErro(e, "Não foi possível alterar.")),
  })

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium text-slate-300">Lembretes automáticos</p>
          <p className="mt-0.5 text-xs leading-relaxed text-slate-500">
            {cliente.reminders_paused
              ? "Pausados. Este cliente não recebe cobrança automática."
              : "Ativos. Ele recebe lembrete 3 dias antes, no vencimento, e com 3, 7 e 15 dias de atraso."}
          </p>
        </div>
        <Button
          variant={cliente.reminders_paused ? "primary" : "secondary"}
          disabled={alternar.isPending}
          onClick={() => alternar.mutate(!cliente.reminders_paused)}
        >
          {cliente.reminders_paused ? "Reativar" : "Pausar"}
        </Button>
      </div>
    </Card>
  )
}

function AbaFinanceiro({ cliente }: { cliente: Customer }) {
  const customerId = cliente.id
  const { data, isLoading, isError } = useQuery({
    queryKey: ["charges"],
    queryFn: async () => (await api.get<PaginatedResponse<Charge>>("/finance/charges/")).data,
  })

  if (isLoading) return <Spinner />
  if (isError) return <ErrorState />

  const cobrancas = data?.results.filter((c) => c.customer === customerId) ?? []

  return (
    <div className="space-y-4">
      <PainelCobranca cliente={cliente} temCobrancas={cobrancas.length > 0} />
      {/* Só para quem paga mensalidade: a régua automática é só dela. O
          cliente Fixo (30/70) é cobrado pessoalmente, por decisão do Geny. */}
      {cliente.billing_type === "RECURRING" && <InterruptorDeLembretes cliente={cliente} />}
    <Card>
      {cobrancas.length === 0 ? (
        <EmptyState message="Nenhuma cobrança ainda." />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Cobrança</Th>
              <Th>Valor</Th>
              <Th>Vencimento</Th>
              <Th>Status</Th>
              <Th>Ações</Th>
            </tr>
          </thead>
          <tbody>
            {cobrancas.map((cobranca) => (
              <LinhaCobranca key={cobranca.id} cobranca={cobranca} />
            ))}
          </tbody>
        </Table>
      )}
    </Card>
    </div>
  )
}

function PainelCobranca({ cliente, temCobrancas }: { cliente: Customer; temCobrancas: boolean }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const cobrarAgora = useMutation({
    mutationFn: () => api.post(`/finance/subscriptions/${cliente.recurring?.id}/charge-now/`),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["charges"] })
      queryClient.invalidateQueries({ queryKey: ["customer", cliente.id] })
      toast.success("Cobrança gerada e enviada no WhatsApp.")
    },
    onError: (e) => toast.error(extrairMensagemErro(e, "Não foi possível cobrar agora.")),
  })

  const alternar = useMutation({
    mutationFn: (rota: "pause" | "resume") =>
      api.post(`/finance/subscriptions/${cliente.recurring?.id}/${rota}/`),
    onSuccess: (_d, rota) => {
      queryClient.invalidateQueries({ queryKey: ["customer", cliente.id] })
      queryClient.invalidateQueries({ queryKey: ["subscriptions"] })
      toast.success(rota === "pause" ? "Cobrança desativada." : "Cobrança reativada.")
    },
    onError: (e) => toast.error(extrairMensagemErro(e, "Não foi possível mudar a cobrança.")),
  })

  if (cliente.billing_type === "RECURRING") {
    if (!cliente.recurring) {
      return (
        <Card>
          <p className="text-sm text-slate-400">
            Cliente recorrente sem mensalidade configurada. Defina o valor e o vencimento em <strong>Editar</strong>.
          </p>
        </Card>
      )
    }
    const pausada = cliente.recurring.status === "PAUSED"
    return (
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm text-slate-300">
            Mensalidade de <strong className="text-slate-100">{formatBRL(cliente.recurring.amount)}</strong> ·
            próximo vencimento <strong className="text-slate-100">{cliente.recurring.next_billing_date}</strong>
            <div className="mt-1 text-xs text-slate-500">
              {pausada
                ? "Cobrança desativada — não sai nada no vencimento até reativar."
                : "A cobrança sai sozinha no vencimento. Use o botão pra cobrar antes ou depois."}
            </div>
          </div>
          <div className="flex gap-2">
            {!pausada && (
              <Button disabled={cobrarAgora.isPending} onClick={() => cobrarAgora.mutate()}>
                {cobrarAgora.isPending ? "Cobrando…" : "Cobrar agora no WhatsApp"}
              </Button>
            )}
            <Button
              variant="secondary"
              disabled={alternar.isPending}
              onClick={() => alternar.mutate(pausada ? "resume" : "pause")}
            >
              {pausada ? "Reativar cobrança" : "Desativar cobrança"}
            </Button>
          </div>
        </div>
      </Card>
    )
  }

  if (!temCobrancas) {
    return (
      <Card>
        <p className="text-sm text-slate-400">
          Cliente fixo sem cobranças. Defina o <strong>valor total do projeto</strong> em <strong>Editar</strong> —
          o sistema cria o sinal (30%) e o saldo (70%) automaticamente.
        </p>
      </Card>
    )
  }
  return null
}

function LinhaCobranca({ cobranca }: { cobranca: Charge }) {
  const toast = useToast()
  const enviar = useMutation({
    mutationFn: () => api.post(`/finance/charges/${cobranca.id}/send-whatsapp/`),
    onSuccess: () => toast.success("Cobrança enviada no WhatsApp."),
    onError: (e) => toast.error(extrairMensagemErro(e, "Não foi possível enviar no WhatsApp.")),
  })
  return (
    <Tr>
      <Td>{ROTULO_TIPO_COBRANCA[cobranca.charge_type] ?? cobranca.charge_type}</Td>
      <Td className="font-medium text-slate-100">{formatBRL(cobranca.amount)}</Td>
      <Td>{cobranca.due_date}</Td>
      <Td>
        <StatusBadge status={cobranca.status} />
      </Td>
      <Td>
        <div className="flex items-center gap-2">
          <Button variant="secondary" onClick={() => enviar.mutate()} disabled={enviar.isPending}>
            {enviar.isPending ? "Enviando…" : "Enviar no WhatsApp"}
          </Button>
          {cobranca.pix_copy_paste ? (
            <button
              type="button"
              className="text-xs text-emerald-400 hover:text-emerald-300"
              onClick={() => {
                navigator.clipboard?.writeText(cobranca.pix_copy_paste)
                toast.success("Pix copia e cola copiado.")
              }}
            >
              copiar Pix
            </button>
          ) : (
            cobranca.payment_link && (
              <button
                type="button"
                className="text-xs text-indigo-400 hover:text-indigo-300"
                onClick={() => {
                  navigator.clipboard?.writeText(cobranca.payment_link)
                  toast.success("Link copiado.")
                }}
              >
                copiar link
              </button>
            )
          )}
        </div>
      </Td>
    </Tr>
  )
}
