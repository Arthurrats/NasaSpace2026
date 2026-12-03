export const calendarCopy = {
  calendar: {
    title: 'Calendário',
    description: 'Explore a atividade histórica de queima, os dias de pico e os meses com mais focos na sua área de interesse.',
    activity: 'Atividade observada',
    history: 'Comparação histórica',
    reference: 'Média plurianual',
    historyUnavailable: 'A média plurianual requer pelo menos dois anos de referência anteriores com arquivos para a mesma área e sensor.',
    detectionNote: 'Os satélites podem registrar mais de um foco para o mesmo incêndio. O acervo local não inclui notificações oficiais.',
    method: 'Os períodos críticos são os três meses com maior média diária de detecções. Um dia é sinalizado quando registra pelo menos dois focos e supera o percentil 90 dos 28 dias anteriores, com um mínimo de 14 dias de referência.',
    dayLegend: 'Mais focos no mês',
    zero: 'Dias sem registros podem incluir lacunas nas observações por satélite.',
  },
  area: 'Área de interesse',
  customArea: 'Limitar por coordenadas',
  drawArea: 'Desenhar área',
  cancelDraw: 'Cancelar desenho',
  clearArea: 'Remover limite por coordenadas',
  drawHint: 'Arraste no mapa para delimitar um retângulo ou use os campos de coordenadas nos filtros.',
  areaError: 'Defina oeste antes de leste e sul antes de norte, dentro dos limites da América do Sul.',
  loading: 'Consultando o histórico de focos…',
  failure: 'Não foi possível consultar o histórico de focos.',
  mapFailure: 'Não foi possível carregar os focos para este recorte.',
};

export const activityCountries = {
  all: 'América do Sul', argentina: 'Argentina', bolivia: 'Bolívia', brasil: 'Brasil', chile: 'Chile',
  colombia: 'Colômbia', equador: 'Equador', guiana: 'Guiana', paraguai: 'Paraguai', peru: 'Peru',
  suriname: 'Suriname', uruguai: 'Uruguai', venezuela: 'Venezuela',
};
