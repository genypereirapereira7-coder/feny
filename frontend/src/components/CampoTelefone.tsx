import { useEffect, useRef, useState } from "react"

import { api } from "../lib/api"
import { Field, Input } from "./ui"

interface Resultado {
  formato_valido: boolean
  tem_whatsapp: boolean | null
  mensagem: string
}

/** Espera a digitação parar antes de perguntar. Chamar a cada tecla faria
 *  uma consulta por caractere — a maioria sobre número ainda incompleto. */
const ESPERA_MS = 700

/** Abaixo disso o número nem começou a ficar plausível (DDD + 8 dígitos é o
 *  menor telefone brasileiro), então nem vale gastar a chamada. */
const MINIMO_DIGITOS = 10

/**
 * Telefone que se verifica sozinho enquanto é digitado.
 *
 * São duas perguntas, e só a segunda importa de verdade: o formato pega erro
 * de digitação, mas um número perfeitamente válido pode não ter WhatsApp
 * nenhum — e como toda cobrança da Feny sai por lá, isso é cobrança que nunca
 * chega. Quem responde as duas é o backend, pra a regra não viver em dois
 * lugares e divergir com o tempo.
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
  const [verificando, setVerificando] = useState(false)
  // Guarda qual número originou a consulta em voo: resposta que chega depois
  // de o campo mudar está falando de outro número e precisa ser descartada.
  const emVoo = useRef("")

  useEffect(() => {
    const digitos = valor.replace(/\D/g, "")
    if (digitos.length < MINIMO_DIGITOS) {
      setResultado(null)
      setVerificando(false)
      return
    }

    setVerificando(true)
    const relogio = setTimeout(async () => {
      emVoo.current = valor
      try {
        const { data } = await api.post<Resultado>("/customers/verificar-telefone/", { phone: valor })
        if (emVoo.current === valor) setResultado(data)
      } catch {
        if (emVoo.current === valor) {
          setResultado({
            formato_valido: true,
            tem_whatsapp: null,
            mensagem: "Não foi possível verificar agora.",
          })
        }
      } finally {
        if (emVoo.current === valor) setVerificando(false)
      }
    }, ESPERA_MS)

    // Digitou de novo antes de dar o tempo: cancela a consulta que ia sair.
    return () => clearTimeout(relogio)
  }, [valor])

  const cor = !resultado
    ? ""
    : resultado.tem_whatsapp
      ? "text-emerald-400"
      : resultado.formato_valido
        ? "text-amber-400"
        : "text-red-400"

  const icone = !resultado ? "" : resultado.tem_whatsapp ? "✓ " : resultado.formato_valido ? "⚠ " : "✕ "

  return (
    <Field label={label}>
      <Input value={valor} onChange={(e) => aoMudar(e.target.value)} placeholder="(69) 99226-4398" />
      {verificando && <p className="mt-1 text-xs text-slate-500">Verificando no WhatsApp…</p>}
      {!verificando && resultado && <p className={`mt-1 text-xs ${cor}`}>{icone}{resultado.mensagem}</p>}
    </Field>
  )
}
