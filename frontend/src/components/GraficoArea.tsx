import { useId, useMemo, useRef, useState } from "react"

/**
 * Série única ao longo do tempo, no espírito do app Bolsa de Valores.
 *
 * Decisões que não são estéticas:
 *
 * - **Uma série só, então sem legenda.** O título já diz o que está plotado;
 *   uma caixinha com um quadrado repetiria o título e gastaria espaço.
 * - **A cor da linha é direção, não identidade.** Verde quando o período
 *   fecha em alta, vermelho em baixa — e nunca sozinha: a seta e o valor com
 *   sinal carregam a mesma informação, pra quem não distingue as duas cores
 *   ler o mesmo estado.
 * - **A cruz acha o X.** Ninguém mira numa linha de 2px; o ponteiro escolhe o
 *   mês mais próximo. O mesmo vale no teclado, com as setas.
 * - **A grade é discreta e sólida.** Tracejado disputa atenção com o dado.
 */

export interface PontoSerie {
  rotulo: string
  rotuloLongo: string
  valor: number
}

const ALTURA = 190
const LARGURA = 640
const MARGEM = { topo: 14, direita: 10, baixo: 26, esquerda: 10 }

const VERDE = "#0ca30c"
const VERMELHO = "#d03b3b"
const GRADE = "#2c2c2a"
const SUPERFICIE = "#0f172a"

function caminho(pontos: { x: number; y: number }[]): string {
  return pontos.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(2)},${p.y.toFixed(2)}`).join(" ")
}

export function GraficoArea({
  serie,
  formatar,
  emAlta,
}: {
  serie: PontoSerie[]
  formatar: (valor: number) => string
  emAlta: boolean
}) {
  const idGradiente = useId()
  const svgRef = useRef<SVGSVGElement>(null)
  const [indiceAtivo, setIndiceAtivo] = useState<number | null>(null)

  const cor = emAlta ? VERDE : VERMELHO

  const { pontos, linhaBase } = useMemo(() => {
    const valores = serie.map((p) => p.valor)
    const maior = Math.max(...valores, 0)
    const menor = Math.min(...valores, 0)
    // Uma folga acima e abaixo pra a linha nunca encostar na borda do desenho.
    const amplitude = maior - menor || Math.max(maior, 1)
    const teto = maior + amplitude * 0.12
    const piso = menor - amplitude * 0.06

    const larguraUtil = LARGURA - MARGEM.esquerda - MARGEM.direita
    const alturaUtil = ALTURA - MARGEM.topo - MARGEM.baixo
    const paraY = (valor: number) => MARGEM.topo + alturaUtil * (1 - (valor - piso) / (teto - piso || 1))

    return {
      pontos: serie.map((p, i) => ({
        x: MARGEM.esquerda + (serie.length === 1 ? larguraUtil / 2 : (larguraUtil * i) / (serie.length - 1)),
        y: paraY(p.valor),
      })),
      // Referência = onde o período começou. É a linha que dá sentido ao
      // "subiu ou caiu": o que está acima dela é ganho sobre o ponto de
      // partida. Uma linha no menor valor da série não significaria nada e
      // ainda pareceria um eixo zero, que ela não é.
      linhaBase: paraY(valores[0]),
    }
  }, [serie])

  if (serie.length === 0) return null

  const ultimo = pontos[pontos.length - 1]
  const area = `${caminho(pontos)} L${ultimo.x.toFixed(2)},${ALTURA - MARGEM.baixo} L${pontos[0].x.toFixed(2)},${ALTURA - MARGEM.baixo} Z`

  const maisProximo = (clientX: number): number => {
    const caixa = svgRef.current?.getBoundingClientRect()
    if (!caixa) return 0
    const proporcao = (clientX - caixa.left) / caixa.width
    const x = proporcao * LARGURA
    let melhor = 0
    let distancia = Infinity
    pontos.forEach((p, i) => {
      const d = Math.abs(p.x - x)
      if (d < distancia) {
        distancia = d
        melhor = i
      }
    })
    return melhor
  }

  const ativo = indiceAtivo === null ? null : { ponto: pontos[indiceAtivo], dado: serie[indiceAtivo] }

  return (
    <div className="relative">
      <svg
        ref={svgRef}
        viewBox={`0 0 ${LARGURA} ${ALTURA}`}
        className="w-full touch-none select-none"
        role="img"
        aria-label={`Evolução mês a mês. Último valor: ${formatar(serie[serie.length - 1].valor)}.`}
        tabIndex={0}
        onPointerMove={(e) => setIndiceAtivo(maisProximo(e.clientX))}
        onPointerLeave={() => setIndiceAtivo(null)}
        onFocus={() => setIndiceAtivo(serie.length - 1)}
        onBlur={() => setIndiceAtivo(null)}
        onKeyDown={(e) => {
          if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return
          e.preventDefault()
          setIndiceAtivo((atual) => {
            const base = atual ?? serie.length - 1
            const passo = e.key === "ArrowLeft" ? -1 : 1
            return Math.min(serie.length - 1, Math.max(0, base + passo))
          })
        }}
      >
        <defs>
          <linearGradient id={idGradiente} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={cor} stopOpacity="0.22" />
            <stop offset="100%" stopColor={cor} stopOpacity="0" />
          </linearGradient>
        </defs>

        {/* Onde o período começou. Sólida e discreta — tracejado competiria
            com o dado. */}
        <line
          x1={MARGEM.esquerda}
          y1={linhaBase}
          x2={LARGURA - MARGEM.direita}
          y2={linhaBase}
          stroke={GRADE}
          strokeWidth="1"
        />

        <path d={area} fill={`url(#${idGradiente})`} />
        <path d={caminho(pontos)} fill="none" stroke={cor} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />

        {/* Ponta da série: anel na cor da superfície pra continuar legível
            onde cruza a linha. O anel também faz parte do alvo do ponteiro. */}
        <circle cx={ultimo.x} cy={ultimo.y} r="4.5" fill={cor} stroke={SUPERFICIE} strokeWidth="2" />

        {ativo && (
          <>
            <line
              x1={ativo.ponto.x}
              y1={MARGEM.topo}
              x2={ativo.ponto.x}
              y2={ALTURA - MARGEM.baixo}
              stroke="#475569"
              strokeWidth="1"
            />
            <circle cx={ativo.ponto.x} cy={ativo.ponto.y} r="4.5" fill={cor} stroke={SUPERFICIE} strokeWidth="2" />
          </>
        )}

        {/* Só as pontas do eixo: o mês exato vem da cruz, e rótulo em todo
            ponto vira ruído numa série de 12 ou 24 meses. */}
        <text x={MARGEM.esquerda} y={ALTURA - 8} fill="#898781" fontSize="11">
          {serie[0].rotulo}
        </text>
        <text x={LARGURA - MARGEM.direita} y={ALTURA - 8} fill="#898781" fontSize="11" textAnchor="end">
          {serie[serie.length - 1].rotulo}
        </text>
      </svg>

      {ativo && (() => {
        // Perto das bordas o balão centralizado vazaria pra fora do cartão:
        // nos extremos ele ancora pelo lado em vez de pelo meio.
        const posicao = (ativo.ponto.x / LARGURA) * 100
        const ancora = posicao < 18 ? "esquerda" : posicao > 82 ? "direita" : "meio"
        const estilo =
          ancora === "esquerda" ? { left: 0 } : ancora === "direita" ? { right: 0 } : { left: `${posicao}%` }
        return (
        <div
          className={`pointer-events-none absolute top-0 rounded-lg border border-slate-700 bg-slate-950/95 px-2.5 py-1.5 shadow-lg ${
            ancora === "meio" ? "-translate-x-1/2" : ""
          }`}
          style={estilo}
        >
          {/* O valor lidera; o mês é secundário — quem está com o ponteiro
              parado já sabe em que mês está, e quer o número. */}
          <p className="text-sm font-semibold text-slate-100">{formatar(ativo.dado.valor)}</p>
          <p className="text-[11px] text-slate-400">{ativo.dado.rotuloLongo}</p>
        </div>
        )
      })()}
    </div>
  )
}
