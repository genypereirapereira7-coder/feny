import {
  Briefcase,
  ChevronDown,
  FileSignature,
  Globe,
  LayoutDashboard,
  LogOut,
  Menu,
  Magnet,
  Receipt,
  Repeat,
  Settings,
  TrendingDown,
  UserCog,
  Users,
} from "lucide-react"
import { useEffect, useState } from "react"
import { Link, NavLink, Outlet, useLocation } from "react-router-dom"
import { PAINEL } from "../lib/rotas"
import { ConviteInstalar } from "./ConviteInstalar"
import { useAuth } from "../lib/auth"
import type { Role } from "../lib/types"

const NOME_PAPEL: Record<Role, string> = {
  ADMIN: "Administrador",
  MANAGER: "Gerente/Dono",
  SALES: "Vendedor",
  DEVELOPER: "Desenvolvedor",
  FINANCE: "Financeiro",
  SUPPORT: "Suporte",
}

const TITULO_ROTA: Record<string, string> = {
  [PAINEL]: "Painel",
  [`${PAINEL}/clientes`]: "Clientes",
  [`${PAINEL}/leads`]: "Leads do site",
  [`${PAINEL}/projetos`]: "Projetos",
  [`${PAINEL}/financeiro/cobrancas`]: "Contas a receber",
  [`${PAINEL}/financeiro/assinaturas`]: "Recorrências",
  [`${PAINEL}/contratos`]: "Contratos",
  [`${PAINEL}/financeiro/despesas`]: "Despesas",
  [`${PAINEL}/equipe`]: "Equipe",
  [`${PAINEL}/configuracoes`]: "Configurações",
}

interface ItemNav {
  to: string
  label: string
  icon: typeof Users
  roles?: Role[]
}
interface GrupoNav {
  label: string
  itens: ItemNav[]
}

// Espelha a matriz de permissões da ARCHITECTURE.md §9 — quem não tem acesso
// a um domínio nem vê o link (a proteção de verdade é sempre o backend).
// Só entram aqui telas que existem de verdade — nada de link morto (spec de
// frontend §93).
const GRUPOS_NAV: GrupoNav[] = [
  { label: "", itens: [{ to: PAINEL, label: "Painel", icon: LayoutDashboard }] },
  {
    label: "Comercial",
    itens: [
      // Lead é a porta de entrada do funil: quem chegou pelo site e ainda não
      // é cliente. Fica antes de Clientes por isso.
      { to: `${PAINEL}/leads`, label: "Leads do site", icon: Magnet, roles: ["ADMIN", "MANAGER", "SALES", "SUPPORT"] },
      { to: `${PAINEL}/clientes`, label: "Clientes", icon: Users },
    ],
  },
  { label: "Projetos", itens: [{ to: `${PAINEL}/projetos`, label: "Projetos", icon: Briefcase }] },
  {
    label: "Financeiro",
    itens: [
      { to: `${PAINEL}/financeiro/cobrancas`, label: "Contas a receber", icon: Receipt, roles: ["ADMIN", "MANAGER", "FINANCE"] },
      { to: `${PAINEL}/financeiro/assinaturas`, label: "Recorrências", icon: Repeat, roles: ["ADMIN", "MANAGER", "FINANCE"] },
      { to: `${PAINEL}/financeiro/despesas`, label: "Despesas", icon: TrendingDown, roles: ["ADMIN", "MANAGER", "FINANCE"] },
    ],
  },
  {
    label: "Sistema",
    itens: [
      { to: `${PAINEL}/contratos`, label: "Contratos", icon: FileSignature },
      { to: `${PAINEL}/equipe`, label: "Equipe", icon: UserCog, roles: ["ADMIN", "MANAGER"] },
      { to: `${PAINEL}/configuracoes`, label: "Configurações", icon: Settings, roles: ["ADMIN"] },
    ],
  },
]

export function Layout() {
  const { user, logout } = useAuth()
  const location = useLocation()
  const [menuAberto, setMenuAberto] = useState(false)
  const [gavetaAberta, setGavetaAberta] = useState(false)
  const [conviteNaTela, setConviteNaTela] = useState(false)

  const grupos = GRUPOS_NAV.map((grupo) => ({
    ...grupo,
    itens: grupo.itens.filter((item) => !item.roles || (user && item.roles.includes(user.role))),
  })).filter((grupo) => grupo.itens.length > 0)

  const tituloPagina = TITULO_ROTA[location.pathname] ?? "Feny"

  // Aba do navegador acompanha a tela. O `index.html` nasce com o título do
  // site público (é o que buscador e prévia de link leem), então sem isto
  // cada aba do painel se chamaria "Feny — sistemas, sites e automações…".
  useEffect(() => {
    document.title = `Feny · ${tituloPagina}`
  }, [tituloPagina])

  return (
    <div className="flex min-h-screen bg-slate-950">
      {/* No celular a barra lateral vira gaveta: 240px fixos numa tela de
          390px não deixariam espaço pro conteúdo. */}
      {gavetaAberta && (
        <button
          type="button"
          aria-label="Fechar menu"
          onClick={() => setGavetaAberta(false)}
          className="fixed inset-0 z-30 bg-slate-950/70 md:hidden"
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-60 shrink-0 flex-col border-r border-slate-800 bg-slate-900 px-3 py-4 transition-transform duration-200 md:static md:z-auto md:translate-x-0 md:bg-slate-900/40 ${
          gavetaAberta ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <Link to={PAINEL} className="mb-6 flex items-center gap-2 px-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-md bg-indigo-600 text-sm font-bold text-white">
            F
          </div>
          <span className="text-base font-semibold text-slate-100">Feny</span>
        </Link>

        <nav className="flex-1 space-y-4">
          {grupos.map((grupo) => (
            <div key={grupo.label || "root"}>
              {grupo.label && (
                <p className="mb-1 px-2 text-[11px] font-semibold uppercase tracking-wider text-slate-600">
                  {grupo.label}
                </p>
              )}
              <div className="space-y-0.5">
                {grupo.itens.map((item) => {
                  const Icon = item.icon
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.to === PAINEL}
                      onClick={() => setGavetaAberta(false)}
                      className={({ isActive }) =>
                        // `py-2.5` no celular: 20px de altura é alvo curto
                        // demais pra uma lista que se navega com o polegar.
                        `flex items-center gap-2 rounded-md px-2 py-2.5 text-sm transition-colors active:bg-slate-700 sm:py-1.5 ${
                          isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                        }`
                      }
                    >
                      <Icon size={16} strokeWidth={2} />
                      {item.label}
                    </NavLink>
                  )
                })}
              </div>
            </div>
          ))}
        </nav>
      </aside>

      <div className="flex flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-800 px-4 py-3 md:px-6">
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              aria-label="Abrir menu"
              onClick={() => setGavetaAberta(true)}
              className="-ml-1 rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200 md:hidden"
            >
              <Menu size={18} />
            </button>
            <h1 className="truncate text-sm font-medium text-slate-300">{tituloPagina}</h1>
          </div>

          <div className="relative">
            <button
              type="button"
              onClick={() => setMenuAberto((atual) => !atual)}
              className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-slate-300 hover:bg-slate-800"
            >
              <div className="flex h-6 w-6 items-center justify-center rounded-full bg-slate-700 text-xs font-medium text-slate-200">
                {(user?.first_name || user?.username || "?").charAt(0).toUpperCase()}
              </div>
              {user?.first_name || user?.username}
              <ChevronDown size={14} />
            </button>

            {menuAberto && (
              <>
                <button
                  type="button"
                  className="fixed inset-0 z-10 cursor-default"
                  aria-label="Fechar menu"
                  onClick={() => setMenuAberto(false)}
                />
                <div className="absolute right-0 z-20 mt-1 w-56 rounded-md border border-slate-800 bg-slate-900 py-1 shadow-lg">
                  <div className="border-b border-slate-800 px-3 py-2">
                    <p className="text-sm text-slate-100">{user?.first_name || user?.username}</p>
                    <p className="text-xs text-slate-500">{user?.email || "—"}</p>
                    <p className="mt-0.5 text-xs text-slate-500">{user && NOME_PAPEL[user.role]}</p>
                  </div>
                  <Link
                    to="/"
                    onClick={() => setMenuAberto(false)}
                    className="flex items-center gap-2 px-3 py-2 text-sm text-slate-300 hover:bg-slate-800"
                  >
                    <Globe size={15} /> Ver o site
                  </Link>
                  <button
                    type="button"
                    onClick={logout}
                    className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-red-400 hover:bg-slate-800"
                  >
                    <LogOut size={15} /> Sair
                  </button>
                </div>
              </>
            )}
          </div>
        </header>
        {/* Sem conta de área segura: o iOS reserva a barra de status e a de
            gestos sozinho (ver index.html). O espaço extra aqui é só pro
            cartão de instalar, que é fixo no rodapé e cobriria o último
            botão da página. */}
        <main className="flex-1 p-4 md:p-6" style={conviteNaTela ? { paddingBottom: "11rem" } : undefined}>
          <Outlet />
        </main>
        <ConviteInstalar aoMudarVisibilidade={setConviteNaTela} />
      </div>
    </div>
  )
}