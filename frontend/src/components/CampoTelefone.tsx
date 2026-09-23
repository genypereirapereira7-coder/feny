import { useMutation } from "@tanstack/react-query"
import { useState } from "react"

import { api } from "../lib/api"
import { Button, Field, Input } from "./ui"

interface Resultado {
  formato_valido: boolean
  tem_whatsapp: boolean | null
  mensagem: string
}

/**
 * Telefone com verificação sob demanda.
 *
 * São duas perguntas diferentes, e só a segunda importa de verdade: o formato
 * pega erro de digitação, mas um número perfeitamente válido pode não ter
 * WhatsApp nenhum — e como toda cobrança da Feny sai por lá, isso é cobrança
 * que nunca chega. O botão pergunta ao WhatsApp antes de salvar, em vez de
 * descobrir semanas depois que ninguém pagou.
 */
export function CampoTelefone({
  valor,
  aoMudar,
  label = "Telefone",
}: {
  valor: string
  aoMudar: (valor: string) => void
  label?: string
}) {
  const [resultado, setResultado] = useState<Resultado | null>(null)

  const verificar = useMutation({
    mutationFn: async () => {
      const resposta = await api.post<Resultado>("/customers/verificar-telefone/", { phone: valor })
      return resposta.data
    },
    onSuccess: (dados) => setResultado(dados),
    onError: () =>
      setResultado({
        formato_valido: false,
        tem_whatsapp: null,
        mensagem: "Não foi possível verificar agora.",
      }),
  })

  const cor = !resultado
    ? ""
    : resultado.tem_whatsapp
      ? "text-emerald-400"
      : resultado.formato_valido
        ? "text-amber-400"
        : "text-red-400"

  return (
    <Field label={label}>
      <div className="flex gap-2">
        <Input
          value={valor}
          onChange={(e) => {
            aoMudar(e.target.value)
            // Mudou o número: o resultado anterior deixou de valer.
            setResultado(null)
          }}
          placeholder="(69) 99226-4398"
        />
        <Button
          type="button"
          variant="secondary"
          disabled={!valor.trim() || verificar.isPending}
          onClick={() => verificar.mutate()}
        >
          {verificar.isPending ? "Verificando…" : "Verificar"}
        </Button>
      </div>
      {resultado && <p className={`mt-1 text-xs ${cor}`}>{resultado.mensagem}</p>}
    </Field>
  )
}
