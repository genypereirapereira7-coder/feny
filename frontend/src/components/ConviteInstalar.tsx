import { Share, SquarePlus, X } from "lucide-react"
import { useEffect, useState } from "react"

/**
 * Convite pra instalar o painel na tela inicial do celular.
 *
 * São dois caminhos diferentes, e é por isso que este componente existe:
 *
 * - **Android/Chrome** dispara `beforeinstallprompt`, e dá pra abrir a caixa
 *   de instalação do próprio sistema num clique.
 * - **iPhone/Safari** não dispara evento nenhum e não tem API de instalação.
 *   Lá, instalar é Compartilhar → "Adicionar à Tela de Início" — um caminho
 *   que quase ninguém descobre sozinho. Sem estas instruções, o iPhone
 *   simplesmente nunca instalaria.
 *
 * Quem já instalou não vê nada (o app abre em `standalone`), e quem dispensar
 * não vê de novo.
 */

const CHAVE_DISPENSADO = "feny_convite_instalar_dispensado"

interface EventoDeInstalacao extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>
}

function jaEstaInstalado(): boolean {
  return (
    window.matchMedia("(display-mode: standalone)").matches ||
    // iOS usa uma propriedade própria em vez do display-mode.
    (window.navigator as { standalone?: boolean }).standalone === true
  )
}

function ehIphoneOuIpad(): boolean {
  const ua = navigator.userAgent
  // iPad moderno se apresenta como Mac; o toque é o que o denuncia.
  return /iPad|iPhone|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)
}

function foiDispensado(): boolean {
  try {
    return localStorage.getItem(CHAVE_DISPENSADO) === "1"
  } catch {
    // Navegador anônimo ou storage bloqueado: mostra o convite, que é o
    // comportamento menos surpreendente.
    return false
  }
}

export function ConviteInstalar({ aoMudarVisibilidade }: { aoMudarVisibilidade?: (visivel: boolean) => void } = {}) {
  const [evento, setEvento] = useState<EventoDeInstalacao | null>(null)
  const [visivel, setVisivel] = useState(false)
  const [noIphone, setNoIphone] = useState(false)

  useEffect(() => {
    if (jaEstaInstalado() || foiDispensado()) return

    // Só em tela de celular: instalar no desktop não é o que foi pedido e
    // atrapalharia quem usa o sistema no computador o dia inteiro.
    const telaDeCelular = window.matchMedia("(max-width: 767px)").matches
    if (!telaDeCelular) return

    if (ehIphoneOuIpad()) {
      setNoIphone(true)
      setVisivel(true)
      return
    }

    const aoPoderInstalar = (e: Event) => {
      // Sem isto o Chrome mostra a barra dele, e ficariam dois convites.
      e.preventDefault()
      setEvento(e as EventoDeInstalacao)
      setVisivel(true)
    }
    window.addEventListener("beforeinstallprompt", aoPoderInstalar)
    return () => window.removeEventListener("beforeinstallprompt", aoPoderInstalar)
  }, [])

  // O cartão é fixo no rodapé: sem avisar o Layout, ele cobriria o último
  // botão da página — que é justamente o de salvar, na maioria das telas.
  useEffect(() => {
    aoMudarVisibilidade?.(visivel)
  }, [visivel, aoMudarVisibilidade])

  if (!visivel) return null

  const dispensar = () => {
    setVisivel(false)
    try {
      localStorage.setItem(CHAVE_DISPENSADO, "1")
    } catch {
      // Sem storage o convite volta na próxima visita. Não é ideal, mas é
      // melhor do que quebrar a tela por causa de um aviso.
    }
  }

  const instalar = async () => {
    if (!evento) return
    await evento.prompt()
    await evento.userChoice
    dispensar()
  }

  return (
    <div className="fixed inset-x-3 z-50 rounded-xl border border-slate-700 bg-slate-900 p-4 shadow-2xl md:hidden"
      // A barra de gestos do iPhone come os últimos pixels: sem a área
      // segura, o "X" de dispensar fica embaixo dela e não recebe o toque.
      style={{ bottom: "max(0.75rem, env(safe-area-inset-bottom))" }}>
      <div className="flex items-start gap-3">
        <img src="/icone-192.png" alt="" className="h-11 w-11 shrink-0 rounded-xl" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-slate-100">Instalar o painel no celular</p>
          <p className="mt-0.5 text-xs leading-relaxed text-slate-400">
            Abre como aplicativo, em tela cheia, direto da tela de início.
          </p>

          {noIphone ? (
            <ol className="mt-3 space-y-1.5 text-xs text-slate-300">
              <li className="flex items-center gap-2">
                <span className="text-slate-500">1.</span>
                Toque em <Share size={13} className="inline text-indigo-400" /> Compartilhar, na barra do Safari
              </li>
              <li className="flex items-center gap-2">
                <span className="text-slate-500">2.</span>
                Escolha <SquarePlus size={13} className="inline text-indigo-400" /> Adicionar à Tela de Início
              </li>
              <li className="flex items-center gap-2">
                <span className="text-slate-500">3.</span>
                Toque em Adicionar
              </li>
            </ol>
          ) : (
            <button
              type="button"
              onClick={instalar}
              className="mt-3 w-full rounded-lg bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-500"
            >
              Instalar
            </button>
          )}
        </div>
        <button
          type="button"
          onClick={dispensar}
          aria-label="Dispensar"
          className="-m-1 shrink-0 p-1 text-slate-500 hover:text-slate-300"
        >
          <X size={16} />
        </button>
      </div>
    </div>
  )
}
