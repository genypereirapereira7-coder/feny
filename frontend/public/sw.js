/**
 * Service worker do painel da Feny.
 *
 * Deliberadamente conservador. Este é um sistema de cobrança: guardar
 * resposta de API em cache faria a tela mostrar "não pago" depois do cliente
 * ter pago, ou um valor de ontem como se fosse o de hoje. Num sistema de
 * dinheiro, dado velho é pior do que nenhum dado.
 *
 * Então a regra é:
 *   /api/ e /contrato/  -> só rede, nunca cache
 *   /assets/...         -> cache primeiro (o nome tem hash, nunca muda)
 *   a casca do painel   -> rede primeiro, cache como rede de segurança
 *   o resto             -> passa direto
 *
 * Ele existe pra duas coisas: deixar o app instalável e fazer o painel abrir
 * mesmo com internet ruim. Não pra funcionar offline de verdade — sem rede,
 * não há cobrança pra mostrar.
 */

// v2: a correção da barra de status do iPhone mora no index.html, que é
// justamente o que este cache guarda. Sem trocar o nome da versão, o app
// instalado continuaria abrindo a casca velha — e o conserto não chegaria
// em quem mais precisa dele. Trocar o nome faz o `activate` apagar a antiga.
const VERSAO = "feny-v2"
const CASCA = "/painel"

self.addEventListener("install", (evento) => {
  evento.waitUntil(
    caches
      .open(VERSAO)
      .then((cache) => cache.addAll([CASCA, "/icone-192.png", "/icone-512.png"]))
      // Falha ao pré-carregar não pode impedir a instalação: melhor um app
      // instalado sem cache do que um app que não instala.
      .catch(() => undefined)
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener("activate", (evento) => {
  evento.waitUntil(
    caches
      .keys()
      .then((chaves) => Promise.all(chaves.filter((c) => c !== VERSAO).map((c) => caches.delete(c))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener("fetch", (evento) => {
  const pedido = evento.request
  if (pedido.method !== "GET") return

  const url = new URL(pedido.url)
  if (url.origin !== self.location.origin) return

  // Dinheiro e documento jurídico nunca saem do cache.
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/contrato/")) return

  // Arquivo com hash no nome: se está no cache, é o arquivo certo.
  if (url.pathname.startsWith("/assets/")) {
    evento.respondWith(
      caches.match(pedido).then(
        (guardado) =>
          guardado ||
          fetch(pedido).then((resposta) => {
            if (resposta.ok) {
              const copia = resposta.clone()
              caches.open(VERSAO).then((cache) => cache.put(pedido, copia))
            }
            return resposta
          }),
      ),
    )
    return
  }

  // A casca do painel: rede primeiro pra sempre pegar a versão nova; o cache
  // só entra quando a rede falha, pra o app abrir em elevador e no ônibus.
  if (pedido.mode === "navigate") {
    evento.respondWith(
      fetch(pedido)
        .then((resposta) => {
          if (resposta.ok) {
            const copia = resposta.clone()
            caches.open(VERSAO).then((cache) => cache.put(CASCA, copia))
          }
          return resposta
        })
        .catch(() => caches.match(CASCA).then((guardado) => guardado || Response.error())),
    )
  }
})
