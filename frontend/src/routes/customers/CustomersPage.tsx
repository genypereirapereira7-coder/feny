import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ArrowDown, ArrowUp, Search } from "lucide-react"
import { type FormEvent, useState } from "react"
import { useNavigate } from "react-router-dom"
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
  Table,
  Td,
  Th,
  Tr,
} from "../../components/ui"
import { api } from "../../lib/api"
import { useAuth } from "../../lib/auth"
import { extrairMensagemErro, useToast } from "../../lib/toast"
import type { BillingType, Customer, CustomerKind, PaginatedResponse, PaymentMethod, ProjectType, RecurrenceType } from "../../lib/types"

const RAZAO_KIND: Record<CustomerKind, string> = { INDIVIDUAL: "Pessoa física", COMPANY: "Pessoa jurídica" }

function IconeOrdenacao({ ordenacao, campo }: { ordenacao: string; campo: string }) {
  if (ordenacao === campo) return <ArrowUp size={12} className="inline" />
  if (ordenacao === `-${campo}`) return <ArrowDown size={12} className="inline" />
  return null
}

export function CustomersPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [modalAberto, setModalAberto] = useState(false)
  const queryClientLista = useQueryClient()
  const toastLista = useToast()

  // Excluir direto da lista: é o caminho pra limpar vários clientes sem
  // abrir a ficha de cada um. O backend recusa quem tem cobrança ligada.
  const excluir = useMutation({
    mutationFn: async (id: string) => {
      try {
        return await api.delete(`/customers/${id}/`)
      } catch (erro) {
        // O backend protege cliente com cobrança. Se for esse o caso, ele
        // avisa `pode_forcar` — aí perguntamos de novo, deixando claro que
        // o histórico financeiro vai junto, e só então forçamos.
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
      queryClientLista.invalidateQueries({ queryKey: ["customers"] })
      toastLista.success("Cliente excluído.")
    },
    onError: (e) => toastLista.error(extrairMensagemErro(e, "Não foi possível excluir o cliente.")),
  })
  const [busca, setBusca] = useState("")
  const [ordenacao, setOrdenacao] = useState("legal_name")

  const { data, isLoading, isError } = useQuery({
    queryKey: ["customers", busca, ordenacao],
    queryFn: async () =>
      (
        await api.get<PaginatedResponse<Customer>>("/customers/", {
          params: { search: busca || undefined, ordering: ordenacao },
        })
      ).data,
  })

  const podeCriar = user && ["ADMIN", "MANAGER", "SALES"].includes(user.role)

  const alternarOrdenacao = (campo: string) => {
    setOrdenacao((atual) => (atual === campo ? `-${campo}` : campo))
  }

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader
        title="Clientes"
        actions={podeCriar && <Button onClick={() => setModalAberto(true)}>Novo cliente</Button>}
      />

      <div className="mb-4 max-w-xs">
        <div className="relative">
          <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
          <Input
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Buscar por nome, documento, e-mail…"
            className="pl-9"
          />
        </div>
      </div>

      {isLoading && <Spinner />}
      {isError && <ErrorState />}

      {data && (
        <Card>
          {data.results.length === 0 ? (
            <EmptyState message={busca ? "Nenhum cliente encontrado." : "Nenhum cliente cadastrado ainda."} />
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th className="cursor-pointer hover:text-slate-200" onClick={() => alternarOrdenacao("legal_name")}>
                    Nome <IconeOrdenacao ordenacao={ordenacao} campo="legal_name" />
                  </Th>
                  <Th>Tipo</Th>
                  <Th>Documento</Th>
                  <Th>Contato</Th>
                  <Th className="cursor-pointer hover:text-slate-200" onClick={() => alternarOrdenacao("created_at")}>
                    Criado em <IconeOrdenacao ordenacao={ordenacao} campo="created_at" />
                  </Th>
                  <Th>Ações</Th>
                </tr>
              </thead>
              <tbody>
                {data.results.map((cliente) => (
                  <Tr key={cliente.id}>
                    <Td className="cursor-pointer font-medium text-slate-100" onClick={() => navigate(`/clientes/${cliente.id}`)}>
                      {cliente.legal_name}
                    </Td>
                    <Td>{RAZAO_KIND[cliente.kind]}</Td>
                    <Td className="font-mono text-xs">{cliente.document}</Td>
                    <Td>
                      <div className="text-xs text-slate-400">
                        {cliente.email && <div>{cliente.email}</div>}
                        {cliente.phone && <div>{cliente.phone}</div>}
                      </div>
                    </Td>
                    <Td className="text-xs text-slate-500">
                      {new Date(cliente.created_at).toLocaleDateString("pt-BR")}
                    </Td>
                    <Td>
                      <Button
                        variant="ghost"
                        disabled={excluir.isPending}
                        onClick={(e) => {
                          e.stopPropagation()
                          if (window.confirm(`Excluir o cliente "${cliente.legal_name}"? Isso não tem volta.`)) {
                            excluir.mutate(cliente.id)
                          }
                        }}
                      >
                        Excluir
                      </Button>
                    </Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {modalAberto && <NovoClienteModal onClose={() => setModalAberto(false)} />}
    </div>
  )
}

function NovoClienteModal({ onClose }: { onClose: () => void }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [kind, setKind] = useState<CustomerKind>("INDIVIDUAL")
  const [legalName, setLegalName] = useState("")
  const [document, setDocument] = useState("")
  const [email, setEmail] = useState("")
  const [phone, setPhone] = useState("")
  const [preferredPaymentMethod, setPreferredPaymentMethod] = useState<PaymentMethod>("PIX")
  const [billingType, setBillingType] = useState<BillingType>("FIXED")
  const [projectType, setProjectType] = useState<ProjectType | "">("")
  const [projectNotes, setProjectNotes] = useState("")
  const [recurringAmount, setRecurringAmount] = useState("")
  const [recurringDueDate, setRecurringDueDate] = useState("")
  const [recurrenceType, setRecurrenceType] = useState<RecurrenceType>("SITE_SYSTEM")
  const [fixedTotalAmount, setFixedTotalAmount] = useState("")
  const [nomeResponsavel, setNomeResponsavel] = useState("")
  const [erro, setErro] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: async () => {
      const resposta = await api.post<Customer>("/customers/", {
        kind,
        legal_name: legalName,
        document,
        email,
        phone,
        preferred_payment_method: preferredPaymentMethod,
        billing_type: billingType,
        project_type: projectType,
        project_notes: projectNotes,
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
      })
      // "Nome do responsável" (spec de frontend §20) não é campo do Customer
      // — é um CustomerContact. Cria um automaticamente quando informado,
      // sem inventar campo nenhum no backend.
      if (nomeResponsavel.trim()) {
        await api.post("/customer-contacts/", { customer: resposta.data.id, name: nomeResponsavel })
      }
      return resposta.data
    },
    onSuccess: (cliente) => {
      queryClient.invalidateQueries({ queryKey: ["customers"] })
      toast.success("Cliente criado com sucesso.")
      onClose()
      navigate(`/clientes/${cliente.id}`)
    },
    onError: (erroRequisicao: unknown) => setErro(extrairMensagemErro(erroRequisicao, "Não foi possível criar o cliente.")),
  })

  const aoSubmeter = (evento: FormEvent) => {
    evento.preventDefault()
    setErro(null)
    mutation.mutate()
  }

  return (
    <Modal title="Novo cliente" onClose={onClose}>
      <form onSubmit={aoSubmeter} className="space-y-3">
        <Field label="Tipo">
          <Select value={kind} onChange={(e) => setKind(e.target.value as CustomerKind)}>
            <option value="INDIVIDUAL">Pessoa física</option>
            <option value="COMPANY">Pessoa jurídica</option>
          </Select>
        </Field>
        <Field label="Como o cliente paga">
          <Select value={billingType} onChange={(e) => setBillingType(e.target.value as BillingType)}>
            <option value="FIXED">Fixo — comprou o sistema (30% + 70%)</option>
            <option value="RECURRING">Recorrente — paga mensalmente</option>
          </Select>
        </Field>
        {billingType === "RECURRING" && (
          <div className="space-y-4 rounded-lg border border-slate-800 bg-slate-900/40 p-4">
            <Field label="Valor da mensalidade (R$)">
              <Input
                type="number"
                step="0.01"
                min="0"
                value={recurringAmount}
                onChange={(e) => setRecurringAmount(e.target.value)}
                placeholder="250.00"
                required
              />
            </Field>
            <Field label="1º vencimento">
              <Input type="date" value={recurringDueDate} onChange={(e) => setRecurringDueDate(e.target.value)} required />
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
          <Field label="Valor total do projeto (opcional — gera as cobranças 30% + 70%)">
            <Input
              type="number"
              step="0.01"
              min="0"
              value={fixedTotalAmount}
              onChange={(e) => setFixedTotalAmount(e.target.value)}
              placeholder="Ex.: 1000.00 — deixe vazio pra definir depois"
            />
          </Field>
        )}
        <Field label="Nome / Razão social">
          <Input value={legalName} onChange={(e) => setLegalName(e.target.value)} required />
        </Field>
        <Field label={kind === "INDIVIDUAL" ? "CPF" : "CNPJ"}>
          <Input value={document} onChange={(e) => setDocument(e.target.value)} required />
        </Field>
        <Field label="E-mail">
          <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Telefone">
          <Input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="(11) 99999-9999" />
        </Field>
        <Field label="Forma de pagamento preferida">
          <Select value={preferredPaymentMethod} onChange={(e) => setPreferredPaymentMethod(e.target.value as PaymentMethod)}>
            <option value="PIX">Pix (copia e cola)</option>
            <option value="BOLETO">Boleto</option>
            <option value="CARD">Cartão</option>
          </Select>
        </Field>
        {kind === "COMPANY" && (
          <Field label="Nome do responsável (opcional)">
            <Input value={nomeResponsavel} onChange={(e) => setNomeResponsavel(e.target.value)} />
          </Field>
        )}

        <Field label="Projeto (opcional — pode definir depois)">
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
            {mutation.isPending ? "Salvando…" : "Criar cliente"}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
