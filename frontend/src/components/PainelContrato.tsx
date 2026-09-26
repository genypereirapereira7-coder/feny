import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { Printer } from "lucide-react"
import { useState } from "react"

import { api } from "../lib/api"
import { useAuth } from "../lib/auth"
import { extrairMensagemErro, useToast } from "../lib/toast"
import type { Contract, PaginatedResponse } from "../lib/types"
import { Button, Card, EmptyState, ErrorState, Field, Input, Select, Spinner, StatusBadge } from "./ui"

/** Rótulo próprio do contrato: "SENT" é compartilhado com orçamento, onde
 * quer dizer só "enviado". Aqui quer dizer que a bola está com o cliente. */
const ROTULO_CONTRATO: Record<string, string> = {
  DRAFT: "rascunho",
  SENT: "aguardando assinatura",
  SIGNED: "assinado",
  CANCELLED: "cancelado",
}

const PROPRIEDADE: Record<string, string> = {
  CLIENT: "Do cliente, após o pagamento integral",
  FENY_LICENSE: "Da Feny, com licença de uso para o cliente",
}

/**
 * Contrato do cliente: gerar, revisar os padrões, mandar assinar e ver a prova.
 *
 * A tela é deliberadamente sequencial — rascunho, enviado, assinado — porque
 * o contrato só pode ser editado no primeiro estado. Depois que o cliente
 * recebeu o link, mudar o texto por baixo dele invalidaria a assinatura, e a
 * tela precisa deixar isso óbvio antes de alguém tentar.
 */
export function PainelContrato({ customerId }: { customerId: string }) {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [editando, setEditando] = useState(false)

  // Mesma régua do backend (ContractPermission). Mostrar um botão que a API
  // vai recusar é pior do que não mostrar: o erro chega como "sem permissão"
  // sem explicar por quê, e parece função quebrada.
  const podeGerenciar = !!user && ["ADMIN", "FINANCE"].includes(user.role)

  const { data, isLoading, isError } = useQuery({
    queryKey: ["contracts", customerId],
    queryFn: async () =>
      (await api.get<PaginatedResponse<Contract>>("/contracts/", { params: { customer: customerId } })).data,
  })

  const invalidar = () => queryClient.invalidateQueries({ queryKey: ["contracts", customerId] })

  const gerar = useMutation({
    mutationFn: () => api.post<Contract>("/contracts/gerar/", { customer: customerId }),
    onSuccess: () => {
      invalidar()
      toast.success("Contrato gerado como rascunho. Revise antes de enviar.")
    },
    onError: (e: unknown) => toast.error(extrairMensagemErro(e, "Não foi possível gerar o contrato.")),
  })

  const enviar = useMutation({
    mutationFn: (id: string) => api.post<Contract & { aviso_whatsapp: string }>(`/contracts/${id}/enviar/`),
    onSuccess: (resposta) => {
      invalidar()
      setEditando(false)
      if (resposta.data.aviso_whatsapp) {
        // O contrato já está aberto pra assinatura: o link na tela continua
        // valendo, só não foi entregue automaticamente.
        toast.error(`Contrato liberado, mas o WhatsApp falhou: ${resposta.data.aviso_whatsapp}. Copie o link e mande à mão.`)
      } else {
        toast.success("Contrato enviado no WhatsApp do cliente.")
      }
    },
    onError: (e: unknown) => toast.error(extrairMensagemErro(e, "Não foi possível enviar o contrato.")),
  })

  const cancelar = useMutation({
    mutationFn: (id: string) => api.post(`/contracts/${id}/cancelar/`),
    onSuccess: () => {
      invalidar()
      toast.success("Contrato cancelado.")
    },
    onError: (e: unknown) => toast.error(extrairMensagemErro(e, "Não foi possível cancelar.")),
  })

  if (isLoading) return <Spinner />
  if (isError) return <ErrorState />

  const contratos = data?.results ?? []

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-medium text-slate-400">Contratos</h2>
        {podeGerenciar && (
          <Button disabled={gerar.isPending} onClick={() => gerar.mutate()}>
            {gerar.isPending ? "Gerando…" : "Gerar contrato"}
          </Button>
        )}
      </div>

      {contratos.length === 0 ? (
        <EmptyState
          message={
            podeGerenciar
              ? "Nenhum contrato ainda. Gere um a partir dos dados do cliente."
              : "Nenhum contrato ainda."
          }
        />
      ) : (
        contratos.map((contrato) => (
          <Card key={contrato.id}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="font-medium text-slate-100">{contrato.number}</p>
                <p className="mt-0.5 text-xs text-slate-500">{contrato.condicoes_pagamento}</p>
              </div>
              <StatusBadge status={contrato.status} label={ROTULO_CONTRATO[contrato.status]} />
            </div>

            {contrato.status === "DRAFT" && podeGerenciar && (
              <div className="mt-4 space-y-3">
                <p className="rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-400">
                  Rascunho. <strong>Depois de enviar, o texto não pode mais mudar</strong> — é isso que faz
                  a assinatura valer. Revise os padrões abaixo antes.
                </p>
                {editando ? (
                  <FormularioCondicoes contrato={contrato} onPronto={() => { invalidar(); setEditando(false) }} />
                ) : (
                  <ResumoCondicoes contrato={contrato} />
                )}
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" onClick={() => setEditando((v) => !v)}>
                    {editando ? "Fechar" : "Ajustar condições"}
                  </Button>
                  <a
                    href={contrato.signing_url}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-300 hover:bg-slate-800"
                  >
                    Ler o contrato inteiro
                  </a>
                  <BotaoImprimir url={contrato.signing_url} />
                  <Button
                    disabled={enviar.isPending}
                    onClick={() => {
                      if (window.confirm("Enviar para assinatura? O texto fica congelado a partir de agora.")) {
                        enviar.mutate(contrato.id)
                      }
                    }}
                  >
                    {enviar.isPending ? "Enviando…" : "Enviar para assinatura"}
                  </Button>
                  <Button variant="ghost" onClick={() => cancelar.mutate(contrato.id)}>
                    Cancelar
                  </Button>
                </div>
              </div>
            )}

            {contrato.status === "SENT" && podeGerenciar && (
              <div className="mt-4 space-y-3">
                <p className="text-xs text-slate-400">
                  Aguardando o cliente assinar. O link já está no WhatsApp dele:
                </p>
                <LinkDeAssinatura url={contrato.signing_url} />
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" disabled={enviar.isPending} onClick={() => enviar.mutate(contrato.id)}>
                    Reenviar no WhatsApp
                  </Button>
                  <BotaoImprimir url={contrato.signing_url} />
                  <Button variant="ghost" onClick={() => cancelar.mutate(contrato.id)}>
                    Cancelar contrato
                  </Button>
                </div>
              </div>
            )}

            {contrato.status === "SIGNED" && (
              <div className="mt-4 space-y-2 rounded-lg border border-emerald-800/60 bg-emerald-500/5 p-3">
                <p className="text-sm font-medium text-emerald-400">✓ Assinado pelo cliente</p>
                <dl className="grid grid-cols-[auto,1fr] gap-x-4 gap-y-1 text-xs text-slate-400">
                  <dt>Quem assinou</dt>
                  <dd className="text-slate-200">{contrato.signer_name}</dd>
                  <dt>CPF</dt>
                  <dd className="text-slate-200">{contrato.signer_document}</dd>
                  <dt>Quando</dt>
                  <dd className="text-slate-200">
                    {contrato.signed_at && new Date(contrato.signed_at).toLocaleString("pt-BR")}
                  </dd>
                  <dt>De onde</dt>
                  <dd className="text-slate-200">{contrato.signer_ip ?? "—"}</dd>
                </dl>
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <BotaoImprimir url={contrato.signing_url} rotulo="Imprimir contrato assinado" />
                  <a
                    href={contrato.signing_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-xs text-indigo-400 hover:underline"
                  >
                    Abrir em nova aba
                  </a>
                </div>
              </div>
            )}
          </Card>
        ))
      )}
    </div>
  )
}

function LinkDeAssinatura({ url }: { url: string }) {
  const toast = useToast()
  return (
    <div className="flex gap-2">
      <Input value={url} readOnly onFocus={(e) => e.currentTarget.select()} />
      <Button
        variant="secondary"
        onClick={() => {
          navigator.clipboard.writeText(url)
          toast.success("Link copiado.")
        }}
      >
        Copiar
      </Button>
    </div>
  )
}

function ResumoCondicoes({ contrato }: { contrato: Contract }) {
  return (
    <dl className="grid grid-cols-[auto,1fr] gap-x-4 gap-y-1 text-xs text-slate-400">
      <dt>Prazo de entrega</dt>
      <dd className="text-slate-200">{contrato.prazo_dias} dias</dd>
      <dt>Garantia</dt>
      <dd className="text-slate-200">{contrato.garantia_dias} dias</dd>
      <dt>Atraso</dt>
      <dd className="text-slate-200">
        multa de {contrato.multa_atraso_percent}% + {contrato.juros_mes_percent}% ao mês, suspensão em{" "}
        {contrato.suspensao_dias} dias
      </dd>
      <dt>Código-fonte</dt>
      <dd className="text-slate-200">{PROPRIEDADE[contrato.propriedade_codigo]}</dd>
    </dl>
  )
}

function FormularioCondicoes({ contrato, onPronto }: { contrato: Contract; onPronto: () => void }) {
  const toast = useToast()
  const [objeto, setObjeto] = useState(contrato.objeto)
  const [prazo, setPrazo] = useState(String(contrato.prazo_dias))
  const [garantia, setGarantia] = useState(String(contrato.garantia_dias))
  const [multa, setMulta] = useState(String(contrato.multa_atraso_percent))
  const [juros, setJuros] = useState(String(contrato.juros_mes_percent))
  const [suspensao, setSuspensao] = useState(String(contrato.suspensao_dias))
  const [propriedade, setPropriedade] = useState(contrato.propriedade_codigo)

  const salvar = useMutation({
    mutationFn: () =>
      api.patch(`/contracts/${contrato.id}/`, {
        objeto,
        prazo_dias: Number(prazo),
        garantia_dias: Number(garantia),
        multa_atraso_percent: multa,
        juros_mes_percent: juros,
        suspensao_dias: Number(suspensao),
        propriedade_codigo: propriedade,
      }),
    onSuccess: () => {
      toast.success("Contrato atualizado.")
      onPronto()
    },
    onError: (e: unknown) => toast.error(extrairMensagemErro(e, "Não foi possível salvar.")),
  })

  return (
    <div className="space-y-3 rounded-lg border border-slate-800 bg-slate-900/40 p-4">
      <Field label="Objeto — o que exatamente a Feny vai entregar">
        <Input value={objeto} onChange={(e) => setObjeto(e.target.value)} />
      </Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Prazo de entrega (dias)">
          <Input type="number" min="1" value={prazo} onChange={(e) => setPrazo(e.target.value)} />
        </Field>
        <Field label="Garantia (dias)">
          <Input type="number" min="0" value={garantia} onChange={(e) => setGarantia(e.target.value)} />
        </Field>
        <Field label="Multa por atraso (%)">
          <Input type="number" step="0.01" min="0" value={multa} onChange={(e) => setMulta(e.target.value)} />
        </Field>
        <Field label="Juros ao mês (%)">
          <Input type="number" step="0.01" min="0" value={juros} onChange={(e) => setJuros(e.target.value)} />
        </Field>
        <Field label="Suspender o serviço após (dias de atraso)">
          <Input type="number" min="1" value={suspensao} onChange={(e) => setSuspensao(e.target.value)} />
        </Field>
        <Field label="Quem fica com o código-fonte">
          <Select value={propriedade} onChange={(e) => setPropriedade(e.target.value as Contract["propriedade_codigo"])}>
            <option value="CLIENT">Cliente, após o pagamento integral</option>
            <option value="FENY_LICENSE">Feny, com licença de uso para o cliente</option>
          </Select>
        </Field>
      </div>
      <Button disabled={salvar.isPending} onClick={() => salvar.mutate()}>
        {salvar.isPending ? "Salvando…" : "Salvar condições"}
      </Button>
    </div>
  )
}


/**
 * Abre o contrato já com a caixa de impressão na tela.
 *
 * O `?imprimir=1` faz a própria página chamar a impressão ao carregar — sem
 * ele, quem clica em "imprimir" cai numa página e precisa descobrir sozinho
 * onde fica o comando, que no celular está escondido atrás do menu de
 * compartilhamento. Salvar em PDF é a mesma caixa.
 */
function BotaoImprimir({ url, rotulo = "Imprimir" }: { url: string; rotulo?: string }) {
  return (
    <a
      href={`${url}?imprimir=1`}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-sm text-slate-300 hover:bg-slate-800"
    >
      <Printer size={14} />
      {rotulo}
    </a>
  )
}
