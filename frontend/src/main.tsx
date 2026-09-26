import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

// Service worker: é ele que torna o painel instalável no celular e faz a
// tela abrir com internet ruim. Registrado depois do `load` pra não disputar
// banda com o primeiro carregamento, que é o que o usuário está esperando.
//
// Falha no registro não pode derrubar nada — sem service worker o sistema
// funciona igual, só não instala.
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => undefined)
  })
}
