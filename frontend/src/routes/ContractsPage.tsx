import { useQuery } from "@tanstack/react-query"
import { FileSignature, Search } from "lucide-react"
import { useState } from "react"
import { useNavigate } from "react-router-dom"

import { api } from "../lib/api"
import { formatBRL } from "../lib/format"
import { PAINEL } from "../lib/rotas"
import type { Contract, PaginatedResponse } from "../lib/types"
import {
  Card,
  EmptyState,
  ErrorState,
  Input,
  PageHeader,
  Spinner,
  StatusBadge,
  Table,
  Td,
  Th,
  Tr,
} from "../components/ui"

type Situacao = "pendentes" | "assinados" | "cancelados"

const ABAS: { id: Situacao; label: string }[] = [
  { id: "pendentes", label: "Sem assinar" },
  { id: "assinados", label: "Assinados" },
  { id: "cancelados", label: "Cancelados" },
]

const ROTULO_CONTRATO: Record<string, string> = {
  DRAFT: "rascunho",
  SENT: "aguardando assinatura",
  SIGNED: "assinado",
  CANCELLED: "cancelado",
}

function formatarCpf(documento: string): string {
  const digitos = (documento ?? "").replace(/\D/g, "")
  if (digitos.length === 11) return `${digitos.slice(0, 3)}.${digitos.slice(3, 6)}.${digitos.slice(6, 9)}-${digitos.slice(9)}`
  if (digitos.length === 14)
    return `${digitos.slice(0, 2)}.${digitos.slice(2, 5)}.${digitos.slice(5, 8)}/${digitos.slice(8, 12)}-${digitos.slice(12)}`
  return documento ?? ""
}

/**
 * Todos os contratos, separados pelo que muda o que você faz a seguir:
 * quem ainda não assinou é trabalho pendente; quem assinou é histórico.
 *
 * A busca é por CPF porque é assim que a pergunta chega na vida real — o
 * cliente liga, diz o CPF, e alguém precisa responder se ele já assinou.
 * Nome falha em homônimo e em grafia diferente do cadastro.
 */
export function ContractsPage() {
  const navigate = useNavigate()
  const [situacao, setSituacao] = useState<Situacao>("pendentes")
  const [busca, setBusca] = useState("")

  const { data, isLoading, isError } = useQuery({
    queryKey: ["contracts", "lista", situacao, busca],
    queryFn: async () =>
      (
        await api.get<PaginatedResponse<Contract>>("/contracts/", {
          params: { situacao, busca: busca.trim() || undefined },
        })
      ).data,
  })

  const contratos = data?.results ?? []

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Contratos" />

      <div className="relative mb-4">
        <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
        <Input
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Buscar por CPF, CNPJ, nome ou número do contrato"
          className="pl-9"
        />
      </div>

      <div className="rolagem-suave mb-4 flex gap-1 overflow-x-auto border-b border-slate-800">
        {ABAS.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => setSituacao(item.id)}
            className={`shrink-0 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium ${
              situacao === item.id
                ? "border-indigo-500 text-slate-100"
                : "border-transparent text-slate-500 hover:text-slate-300"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {isLoading && <Spinner />}
      {isError && <ErrorState />}

      {data && (
        <Card>
          {contratos.length === 0 ? (
            <EmptyState
              message={
                busca
                  ? `Nenhum contrato encontrado para "${busca}".`
                  : situacao === "pendentes"
                    ? "Nenhum contrato aguardando assinatura."
                    : situacao === "assinados"
                      ? "Nenhum contrato assinado ainda."
                      : "Nenhum contrato cancelado."
              }
            />
          ) : (
            <Table>
              <thead>
                <tr>
                  {/* Colunas secundárias somem no celular: seis colunas numa tela de
                      390px empurram a ação pra fora da borda, e o que sobra é
                      uma tabela que ninguém consegue usar sem arrastar de lado. */}
                  <Th className="hidden sm:table-cell">Contrato</Th>
                  <Th>Cliente</Th>
                  <Th className="hidden sm:table-cell">CPF / CNPJ</Th>
                  <Th className="hidden sm:table-cell">Valor</Th>
                  <Th>{situacao === "assinados" ? "Assinado em" : "Situação"}</Th>
                  <Th></Th>
                </tr>
              </thead>
              <tbody>
                {contratos.map((contrato) => (
                  <Tr key={contrato.id}>
                    <Td className="hidden font-medium text-slate-100 sm:table-cell">{contrato.number}</Td>
                    <Td
                      className="cursor-pointer text-slate-200 hover:text-indigo-400"
                      onClick={() => navigate(`${PAINEL}/clientes/${contrato.customer}`)}
                    >
                      {contrato.customer_name}
                    </Td>
                    <Td className="hidden tabular-nums sm:table-cell">{formatarCpf(contrato.customer_document)}</Td>
                    <Td className="hidden sm:table-cell">{contrato.total_amount ? formatBRL(contrato.total_amount) : "—"}</Td>
                    <Td>
                      {situacao === "assinados" && contrato.signed_at ? (
                        <span title={`Assinado por ${contrato.signer_name}`}>
                          {new Date(contrato.signed_at).toLocaleDateString("pt-BR")}
                        </span>
                      ) : (
                        <StatusBadge status={contrato.status} label={ROTULO_CONTRATO[contrato.status]} />
                      )}
                    </Td>
                    <Td>
                      <a
                        href={contrato.signing_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-indigo-400 hover:underline"
                      >
                        <FileSignature size={13} />
                        Abrir
                      </a>
                    </Td>
                  </Tr>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}
    </div>
  )
}
