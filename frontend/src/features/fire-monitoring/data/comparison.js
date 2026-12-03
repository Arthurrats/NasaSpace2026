import { regions } from './demo.js';
import { withTerritory } from './quadrants.js';
import { loadCountryTerritory, rectangularArea } from './territories.js';

export async function compareRegion(region, { sensor, startDate, endDate }, signal) {
  const { country, territory, area, outsideArchive } = region;
  const name = country?.label ?? territory?.name ?? region.label;
  const type = country ? 'País' : territory?.label ?? 'Área desenhada';
  const context = territory?.context;
  if (outsideArchive) {
    return {
      name, type, context, bounds: territory.bounds, outline: territory.outline, geometry: territory.geometry,
      areaKm2: territory.area, points: [], summary: null,
    };
  }
  const params = new URLSearchParams({
    sensor, country: country?.id ?? 'all', start_date: startDate, end_date: endDate,
  });
  const bbox = territory?.bounds ?? area;
  if (bbox) params.set('bbox', bbox.flat().join(','));

  const response = await withTerritory(territory, params, signal, () => fetch('/api/summary?' + params, { signal }));
  if (!response.ok) throw new Error('Não foi possível consultar a região.');
  const summary = await response.json();
  if (!Number.isInteger(summary.total_detections) || !Number.isFinite(summary.total_frp_mw)) {
    throw new Error('O resumo da região está incompleto.');
  }

  const boundary = country
    ? region.boundary ?? await loadCountryTerritory(country.iso3, signal).catch(() => { signal.throwIfAborted(); return null; })
    : territory;
  const bounds = bbox ?? boundary?.bounds ?? regions.southAmerica.bounds;
  params.delete('bbox');
  if (area) params.set('clip', area.flat().join(','));
  const version = response.headers.get('ETag');
  if (version) params.set('v', version);
  return {
    name, type, context,
    areaKm2: area ? rectangularArea(area) : boundary?.area,
    bounds,
    outline: boundary?.outline,
    geometry: boundary?.geometry,
    points: summary.total_detections ? { tileQuery: params.toString() } : [],
    summary,
  };
}

export function regionMetrics({ summary, areaKm2 }, days) {
  if (!summary) return {};
  const detections = summary.total_detections;
  const frp = summary.frp_distribution;
  return {
    detections,
    density: areaKm2 > 0 ? detections / areaKm2 * 1000 : null,
    daily: detections / days,
    activeDays: summary.by_day?.length,
    peak: summary.peak_day?.detections ?? 0,
    peakDate: summary.peak_day?.date,
    power: frp?.samples > 0 ? summary.total_frp_mw : null,
    median: frp?.median_mw,
    coverage: detections > 0 && Number.isFinite(frp?.samples) ? frp.samples / detections * 100 : null,
  };
}

export function compareValues(values) {
  if (!values.every(Number.isFinite)) return null;
  if (values[0] === values[1]) return { tied: true };
  const higher = values[0] > values[1] ? 0 : 1;
  const high = values[higher];
  const low = values[1 - higher];
  const gap = high - low;
  return {
    higher, gap,
    above: low > 0 ? gap / low : null,
    below: gap / high,
  };
}
