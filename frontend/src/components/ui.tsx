import { CheckCircle2, Circle, Clock, XCircle } from "lucide-react"
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TdHTMLAttributes,
  TextareaHTMLAttributes,
  ThHTMLAttributes,
} from "react"

/** Kit de componentes visuais compartilhado — tema escuro único (não
 * alternável) usado em todas as telas. Centralizar aqui evita repetir a
 * mesma classe Tailwind em cada tela nova. */

export function Button({
  variant = "primary",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" | "ghost" }) {
  const estilos = {
    primary: "bg-indigo-600 text-white hover:bg-indigo-500 disabled:bg-indigo-900 disabled:text-indigo-400",
    secondary: "border border-slate-700 text-slate-200 hover:bg-slate-800 disabled:opacity-40",
    danger: "bg-red-600 text-white hover:bg-red-500 disabled:bg-red-900 disabled:text-red-400",
    ghost: "text-slate-300 hover:bg-slate-800 disabled:opacity-40",
  }
  return (
    <button
      // `min-h-11` (44px) é a medida que a Apple define como alvo mínimo de
      // toque — abaixo disso o dedo erra. No desktop o botão volta ao
      // tamanho compacto, onde o ponteiro acerta 30px sem esforço.
      //
      // `active:scale-[0.97]` é a resposta ao toque: sem ela, entre o dedo
      // encostar e a tela mudar existe um silêncio que faz a pessoa tocar de
      // novo, achando que não pegou.
      className={`inline-flex min-h-11 items-center justify-center rounded-md px-3.5 py-2 text-sm font-medium transition-all duration-150 active:scale-[0.97] disabled:cursor-not-allowed disabled:active:scale-100 sm:min-h-0 sm:px-3 sm:py-1.5 ${estilos[variant]} ${className}`}
      {...props}
    />
  )
}

// No iOS, focar um campo com letra menor que 16px faz o Safari dar zoom na
// página sozinho — e ele não volta: o resto da navegação fica deslocado, com
// o conteúdo passando da borda. `text-base` (16px) no celular evita isso;
// no desktop a letra volta a 14px, onde o zoom não existe.
export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      {...props}
      className={`w-full rounded-md border border-slate-700 bg-slate-900 px-3 py-2.5 text-base text-slate-100 sm:py-2 sm:text-sm placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none disabled:opacity-50 ${props.className ?? ""}`}
    />
  )
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...props}
      className={`w-full rounded-md border border-slate-700 bg-slate-900 px-3 py-2.5 text-base text-slate-100 sm:py-2 sm:text-sm placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none disabled:opacity-50 ${props.className ?? ""}`}
    />
  )
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      {...props}
      className={`w-full rounded-md border border-slate-700 bg-slate-900 px-3 py-2.5 text-base text-slate-100 sm:py-2 sm:text-sm focus:border-indigo-500 focus:outline-none disabled:opacity-50 ${props.className ?? ""}`}
    />
  )
}

export function Label({ children, htmlFor }: { children: ReactNode; htmlFor?: string }) {
  return (
    <label htmlFor={htmlFor} className="mb-1 block text-xs font-medium text-slate-400">
      {children}
    </label>
  )
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <Label>{label}</Label>
      {children}
    </div>
  )
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-lg border border-slate-800 bg-slate-900 ${className}`}>{children}</div>
}

export function PageHeader({ title, actions }: { title: string; actions?: ReactNode }) {
  return (
    // `flex-wrap`: num celular o título e os botões não cabem na mesma linha,
    // e sem quebrar o botão sairia pela borda direita — visível, mas fora do
    // alcance do dedo.
    <div className="mb-5 flex flex-wrap items-center justify-between gap-3 sm:mb-6">
      <h1 className="text-xl font-semibold text-slate-100">{title}</h1>
      {actions}
    </div>
  )
}

export function Spinner() {
  return <p className="text-sm text-slate-500">Carregando…</p>
}

export function ErrorState({ message }: { message?: string }) {
  return <p className="text-sm text-red-400">{message ?? "Algo deu errado."}</p>
}

export function EmptyState({ message }: { message: string }) {
  return <p className="py-8 text-center text-sm text-slate-500">{message}</p>
}

// Nunca só cor (spec de frontend §57/§58) — cada categoria também tem um
// ícone e o texto do próprio status continua sempre visível.
type CategoriaStatus = "sucesso" | "espera" | "erro" | "neutro"

const CATEGORIA_POR_STATUS: Record<string, CategoriaStatus> = {
  APPROVED: "sucesso",
  PAID: "sucesso",
  SENT: "espera",
  SIGNED: "sucesso",
  ACCEPTED: "sucesso",
  DELIVERED: "sucesso",
  ACTIVE: "sucesso",
  PROCESSED: "sucesso",
  MAINTENANCE: "sucesso",
  RESOLVED: "sucesso",
  OPEN: "espera",
  IN_PROGRESS: "espera",
  PENDING: "espera",
  PENDING_APPROVAL: "espera",
  PROCESSING: "espera",
  AWAITING_INITIAL_PAYMENT: "espera",
  AWAITING_FINAL_PAYMENT: "espera",
  AWAITING_CLIENT_ACCEPTANCE: "espera",
  PAUSED: "espera",
  RECEIVED: "espera",
  IN_DEVELOPMENT: "espera",
  REJECTED: "erro",
  CANCELLED: "erro",
  FAILED: "erro",
  OVERDUE: "erro",
  IGNORED: "neutro",
  DRAFT: "neutro",
  // Leads do site (apps/leads/models.py::LeadStatus): "novo" e "em contato"
  // são fila de trabalho (âmbar), qualificado/convertido são avanço real
  // (verde) e descartado é histórico encerrado, não erro.
  NEW: "espera",
  CONTACTED: "espera",
  QUALIFIED: "sucesso",
  CONVERTED: "sucesso",
  DISCARDED: "neutro",
}

const ESTILO_POR_CATEGORIA: Record<CategoriaStatus, string> = {
  sucesso: "bg-emerald-500/15 text-emerald-400",
  espera: "bg-amber-500/15 text-amber-400",
  erro: "bg-red-500/15 text-red-400",
  neutro: "bg-slate-700/40 text-slate-300",
}

function IconeStatus({ categoria }: { categoria: CategoriaStatus }) {
  const tamanho = 12
  if (categoria === "sucesso") return <CheckCircle2 size={tamanho} />
  if (categoria === "espera") return <Clock size={tamanho} />
  if (categoria === "erro") return <XCircle size={tamanho} />
  return <Circle size={tamanho} />
}

/** O banco guarda os status em inglês (é o vocabulário do código, e mudar
 * isso quebraria migrações e integração). A tela é outra coisa: quem usa o
 * sistema trabalha em português, e "OVERDUE" não diz nada pra quem precisa
 * agir. A tradução mora aqui, num lugar só, pra nenhuma tela reinventar o
 * nome do mesmo estado. */
export const ROTULO_POR_STATUS: Record<string, string> = {
  // Cobranças
  PENDING: "aguardando pagamento",
  PROCESSING: "processando",
  PAID: "pago",
  OVERDUE: "vencida",
  CANCELLED: "cancelada",
  FAILED: "falhou",
  // Projetos
  PENDING_APPROVAL: "aguardando aprovação",
  APPROVED: "aprovado",
  AWAITING_INITIAL_PAYMENT: "aguardando sinal",
  INITIAL_PAYMENT_CONFIRMED: "sinal pago",
  IN_DEVELOPMENT: "em desenvolvimento",
  DEVELOPMENT_COMPLETED: "desenvolvimento concluído",
  AWAITING_CLIENT_ACCEPTANCE: "aguardando aceite do cliente",
  ACCEPTED: "aceito pelo cliente",
  AWAITING_FINAL_PAYMENT: "aguardando saldo",
  FINAL_PAYMENT_CONFIRMED: "saldo pago",
  DELIVERED: "entregue",
  MAINTENANCE: "em manutenção",
  // Assinaturas / clientes
  ACTIVE: "ativa",
  PAUSED: "pausada",
  // Orçamentos e contratos (o contrato usa rótulo próprio, ver PainelContrato)
  DRAFT: "rascunho",
  SENT: "enviado",
  SIGNED: "assinado",
  REJECTED: "recusado",
  // Notificações
  PROCESSED: "processada",
  IGNORED: "ignorada",
  RECEIVED: "recebida",
  // Chamados
  OPEN: "aberto",
  IN_PROGRESS: "em andamento",
  RESOLVED: "resolvido",
  // Leads do site
  NEW: "novo",
  CONTACTED: "em contato",
  QUALIFIED: "qualificado",
  CONVERTED: "convertido",
  DISCARDED: "descartado",
}

/** Tipo de cobrança em português. "Sinal" e "saldo" são as palavras que o
 * cliente ouve ao telefone — usar as mesmas na tela evita ter que traduzir
 * de cabeça no meio de uma conversa de cobrança. */
export const ROTULO_TIPO_COBRANCA: Record<string, string> = {
  INITIAL: "Sinal (30%)",
  FINAL: "Saldo (70%)",
  RECURRING: "Mensalidade",
  SCOPE_CHANGE: "Alteração de escopo",
}

/** Forma de pagamento. As chaves minúsculas vêm do Mercado Pago (é o que ele
 * devolve em `payment_method_id`), as maiúsculas são as nossas — as duas
 * aparecem na mesma tela, então moram na mesma tabela. */
export const ROTULO_FORMA_PAGAMENTO: Record<string, string> = {
  PIX: "Pix",
  BOLETO: "Boleto",
  CREDIT_CARD: "Cartão de crédito",
  pix: "Pix",
  bolbradesco: "Boleto",
  credit_card: "Cartão de crédito",
  debit_card: "Cartão de débito",
  account_money: "Saldo Mercado Pago",
}

export function rotuloFormaPagamento(codigo: string): string {
  return ROTULO_FORMA_PAGAMENTO[codigo] ?? codigo
}

/** `label` só é necessário quando a tela quer um nome diferente do padrão —
 * o normal é não passar nada e receber o português da tabela acima. */
export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const categoria = CATEGORIA_POR_STATUS[status] ?? "neutro"
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${ESTILO_POR_CATEGORIA[categoria]}`}
    >
      <IconeStatus categoria={categoria} />
      {label ?? ROTULO_POR_STATUS[status] ?? status.replaceAll("_", " ").toLowerCase()}
    </span>
  )
}

export function Table({ children }: { children: ReactNode }) {
  return (
    // `rolagem-suave` (index.css) dá inércia ao arrasto e esconde a barra:
    // sem ela, o dedo solta a rolagem no meio e a tabela parece travada.
    <div className="rolagem-suave overflow-x-auto rounded-lg border border-slate-800">
      <table className="w-full text-left text-sm">{children}</table>
    </div>
  )
}

export function Th({ children, className = "", ...props }: ThHTMLAttributes<HTMLTableCellElement>) {
  return (
    <th className={`border-b border-slate-800 bg-slate-900 px-4 py-2 font-medium text-slate-400 ${className}`} {...props}>
      {children}
    </th>
  )
}

export function Td({ children, className = "", ...props }: TdHTMLAttributes<HTMLTableCellElement>) {
  return (
    <td className={`border-b border-slate-800 px-4 py-2.5 text-slate-200 ${className}`} {...props}>
      {children}
    </td>
  )
}

export function Tr({ children }: { children: ReactNode }) {
  // `active:` é o que o toque enxerga: `hover:` não existe no celular, então
  // sem ele a linha não dá nenhum sinal de que recebeu o toque.
  return <tr className="transition-colors hover:bg-slate-900/60 active:bg-slate-800/70">{children}</tr>
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    // No celular a caixa sobe de baixo e encosta nas bordas, como app
    // nativo: centralizada e com margem, ela sobra pouco espaço pro
    // formulário e o teclado cobre metade do que restou. No desktop
    // continua centralizada, que é onde o olho procura.
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/60 sm:items-center sm:p-4">
      <div
        className="animar-subida max-h-[88vh] w-full overflow-y-auto rounded-t-2xl border border-slate-800 bg-slate-900 p-5 shadow-xl sm:max-h-[90vh] sm:max-w-lg sm:rounded-lg sm:p-6"
        style={{ paddingBottom: "max(1.25rem, env(safe-area-inset-bottom))" }}
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-slate-100">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar"
            // Alvo de 44px: um "✕" de 14px é impossível de acertar com o dedo.
            className="-m-2 flex h-11 w-11 items-center justify-center text-slate-400 transition-colors active:text-slate-100 sm:h-auto sm:w-auto sm:hover:text-slate-200"
          >
            ✕
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

/** Confirmação pra operação crítica (spec de frontend §51) — título,
 * consequência, cancelar/confirmar. Usar pra aprovar orçamento, cancelar
 * cobrança/recorrência, remover usuário e afins; não pra toda ação. */
export function ConfirmDialog({
  title,
  description,
  confirmLabel = "Confirmar",
  danger = false,
  onConfirm,
  onClose,
  loading = false,
}: {
  title: string
  description: ReactNode
  confirmLabel?: string
  danger?: boolean
  onConfirm: () => void
  onClose: () => void
  loading?: boolean
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
      <div className="w-full max-w-sm rounded-lg border border-slate-800 bg-slate-900 p-6">
        <h2 className="mb-2 text-base font-semibold text-slate-100">{title}</h2>
        <div className="mb-5 text-sm text-slate-400">{description}</div>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={loading}>
            Cancelar
          </Button>
          <Button variant={danger ? "danger" : "primary"} onClick={onConfirm} disabled={loading}>
            {loading ? "Processando…" : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  )
}
