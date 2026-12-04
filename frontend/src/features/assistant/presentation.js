import { sectorNames } from '../../content/platform.js';

const numbers = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });
export const formatNumber = value => Number.isFinite(value) ? numbers.format(value) : '—';
const date = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeZone: 'UTC' });
const month = new Intl.DateTimeFormat('pt-BR', { month: 'short', timeZone: 'UTC' });
const displayDate = value => typeof value === 'string' && Number.isFinite(Date.parse(value))
  ? date.format(new Date(value)) : '—';
const countries = {
  Brazil: 'Brasil', Bolivia: 'Bolívia', Colombia: 'Colômbia', Ecuador: 'Equador',
  Guyana: 'Guiana', Paraguay: 'Paraguai', Suriname: 'Suriname', Uruguay: 'Uruguai',
  brasil: 'Brasil', bolivia: 'Bolívia', colombia: 'Colômbia', equador: 'Equador', guiana: 'Guiana',
  paraguai: 'Paraguai', uruguai: 'Uruguai',
};
const labels = { day: 'Dia', night: 'Noite', unknown: 'Desconhecido', low: 'Baixa', medium: 'Média', high: 'Alta' };
const bands = ['Abaixo de 10 MW', '10 a <50 MW', '50 a <100 MW', '100 a <500 MW', '500 MW ou mais'];
const power = value => Number.isFinite(value) ? formatNumber(value) + ' MW' : '—';
const country = value => countries[value] ?? (value ? value[0].toUpperCase() + value.slice(1) : '—');

export function describeFilters(filters = {}) {
  const area = filters.state_name ?? (filters.region ? filters.region[0].toUpperCase() + filters.region.slice(1) : filters.state ? 'UF ' + filters.state
    : filters.country && filters.country !== 'all' ? country(filters.country) : null);
  const sensor = filters.sensor && filters.sensor !== 'all' ? filters.sensor.toUpperCase() : null;
  const period = filters.start_date || filters.end_date
    ? [filters.start_date && displayDate(filters.start_date), filters.end_date && displayDate(filters.end_date)].filter(Boolean).join(' a ')
    : filters.year;
  const acquisition = filters.daynight === 'day' ? 'Diurnas' : filters.daynight === 'night' ? 'Noturnas' : null;
  const minimum = filters.min_frp_mw != null ? 'FRP ≥ ' + power(Number(filters.min_frp_mw)) : null;
  return [area, sensor, period, acquisition, minimum, filters.bbox && 'Área delimitada'].filter(Boolean).join(' · ');
}

export function describeQuery({ tool, arguments: args, data }) {
  const filters = data.filters ?? args;
  if (tool === 'consultar_serie' && !filters.start_date && !filters.end_date) {
    return describeFilters({ ...filters, start_date: data.data[0]?.start_date, end_date: data.data.at(-1)?.end_date });
  }
  return describeFilters({ ...filters, year: filters.year ?? data.year ?? data.reference_year });
}

export function metrics(query) {
  const data = query.data;
  if (data.indicators) return data.indicators.map(({ label, value }) => [label, formatNumber(value)]);
  if (query.tool === 'consultar_frp') {
    const distribution = data.frp_distribution ?? {};
    return [
      ['FRP acumulada', power(data.total_frp_mw)],
      ['Medições válidas', formatNumber(distribution.samples)],
      ['FRP mediana', power(distribution.median_mw)],
      ['FRP máxima', power(distribution.max_mw)],
    ];
  }
  return [
    ['Detecções', formatNumber(data.total_detections)],
    ['FRP acumulada', power(data.total_frp_mw)],
    ['Dia de pico', displayDate(data.peak_day?.date)],
  ];
}

export function bars(query) {
  const { tool, data } = query;
  if (tool === 'consultar_setores') return data.data.map(row => ({ label: sectorNames[row.sector], value: row.detections }));
  if (['comparar_recortes', 'comparar_multiplos_recortes'].includes(tool)) return data.areas.map((area, index) => ({
    id: index, label: describeFilters(area.filters) || 'Recorte ' + (index + 1), value: area.total_detections,
  }));
  if (tool === 'consultar_frp') return data.by_frp_band.map(row => ({ label: bands[row.band], value: row.detections }));
  const group = Object.entries(data).find(([key]) => key.startsWith('by_'));
  if (!group) return [];
  const key = ({ by_daynight: 'period' })[group[0]] ?? group[0].slice(3);
  return group[1].map(row => {
    const value = row[key];
    const label = key === 'country' ? country(value) : key === 'hour' ? value + 'h UTC' : labels[value] ?? value;
    return { label: String(label), value: row.detections };
  });
}

function seriesRows({ tool, data }) {
  if (tool === 'analisar_atividade') return data.months;
  if (tool === 'consultar_previsao') return [...data.observed, ...data.predictions];
  return data.data;
}

export function trend(query) {
  const monthly = query.data.period === 'month' || query.data.frequency === 'month' || query.tool === 'analisar_atividade';
  const points = seriesRows(query).map(row => {
    const day = row.date ?? row.start_date;
    const label = monthly && day ? month.format(new Date(day)).replace('.', '') : displayDate(day).slice(0, 5);
    return { label, detail: displayDate(day), value: row.estimate ?? row.detections };
  });
  return { points, projectedFrom: query.tool === 'consultar_previsao' && query.data.predictions.length
    ? query.data.observed.length : undefined };
}

export function comparisonTrend(query, reference) {
  const primary = trend(query);
  if (!reference) return primary;
  const comparison = trend(reference);
  const label = item => {
    const { country, state, state_name, sensor } = item.data.filters ?? item.arguments;
    return describeFilters({ country, state, state_name, sensor });
  };
  return {
    points: primary.points.map((point, index) => ({ ...point, reference: comparison.points[index]?.value })),
    primaryLabel: label(query) || 'Primeiro recorte',
    referenceLabel: label(reference) || 'Segundo recorte',
  };
}

export function table(query) {
  const { tool, data } = query;
  if (tool === 'listar_paises') return {
    headers: ['País', 'Filtro', 'ISO'],
    rows: data.countries.map(row => [country(row.name), row.id, row.iso3]),
  };
  if (['consultar_deteccoes', 'pontos_maior_frp'].includes(tool)) return {
    headers: ['Data', 'País', 'Sensor', 'Latitude', 'Longitude', 'FRP'],
    rows: data.data.map(row => [displayDate(row.date), country(row.country), row.sensor, row.latitude, row.longitude, power(row.frp_mw)]),
  };
  if (['comparar_recortes', 'comparar_multiplos_recortes'].includes(tool)) return {
    headers: ['Recorte', 'Detecções', 'FRP', 'Dia de pico'],
    rows: data.areas.map((row, index) => [describeFilters(row.filters) || 'Recorte ' + (index + 1), formatNumber(row.total_detections), power(row.total_frp_mw), displayDate(row.peak_day?.date)]),
  };
  if (tool === 'consultar_setores') return {
    headers: ['Setor', 'Detecções', 'Dias ativos', 'FRP'],
    rows: data.data.map(row => [sectorNames[row.sector], formatNumber(row.detections), formatNumber(row.active_days), power(row.frp_mw)]),
  };
  if (tool === 'listar_modelos_previsao') return {
    headers: ['Método', 'Identificador', 'Horizonte padrão'],
    rows: Object.entries(data.models).map(([id, model]) => [model.name ?? id, id, model.default_horizon]),
  };
  return {
    headers: ['Início', 'Fim', 'Detecções', 'Tipo'],
    rows: seriesRows(query).map(row => [
      displayDate(row.start_date ?? row.date), row.end_date ? displayDate(row.end_date) : '—',
      formatNumber(row.detections ?? row.estimate), tool === 'media_movel_deteccoes' ? 'Média móvel' : row.estimate == null ? 'Observada' : 'Estimada',
    ]),
  };
}
