// O backend sempre manda valor monetário como string decimal ("3000.00") —
// nunca number, pra não arredondar por engano em ponto flutuante em
// nenhuma etapa (ARCHITECTURE.md §8.4). Formatar é só exibição.
//
// `number` é aceito por um caso só: geometria de gráfico. Desenhar uma linha
// exige aritmética, então ali a conversão é inevitável — e o resultado nunca
// volta pro banco, só vira pixel e texto na tela. Em qualquer outro lugar,
// continue passando a string que veio da API.
export function formatBRL(valor: string | number): string {
  const numero = typeof valor === "number" ? valor : Number(valor)
  if (Number.isNaN(numero)) return String(valor)
  return numero.toLocaleString("pt-BR", { style: "currency", currency: "BRL" })
}
