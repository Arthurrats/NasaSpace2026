<script>
  import { onMount, tick } from 'svelte';
  import ActivityTrend from '../features/fire-monitoring/components/ActivityTrend.svelte';
  import FireMap from '../features/fire-monitoring/components/FireMap.svelte';
  import MapLegend from '../features/fire-monitoring/components/MapLegend.svelte';
  import { formatCount, formatMetric, formatDate, fromDate } from '../features/fire-monitoring/data/activity.js';
  import { csvText, downloadCsv } from '../features/fire-monitoring/data/csv.js';
  import { activityCountries } from '../content/fireActivity.js';
  import { regions } from '../features/fire-monitoring/data/demo.js';

  const mapLimits = regions.southAmerica.bounds;
  const noPoints = [];
  const sensors = { all: 'MODIS + VIIRS', modis: 'MODIS', viirs: 'VIIRS' };
  const dayLabel = new Intl.DateTimeFormat('pt-BR', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const monthLabel = new Intl.DateTimeFormat('pt-BR', { month: 'short', year: 'numeric', timeZone: 'UTC' });
  let models = $state.raw(null);
  let model = $state('');
  let country = $state('all');
  let sensor = $state('all');
  let horizon = $state();
  let year = $state('');
  let loading = $state(false);
  let catalogueError = $state(false);
  let error = $state('');
  let result = $state.raw(null);
  let bounds = $state.raw(null);
  let drawing = $state(false);
  let form = $state();
  const controller = new AbortController();
  const spec = $derived(models?.[model]);
  const years = $derived(result?.country === country && result?.sensor === sensor ? result.data.available_years : []);
  const rows = $derived(result ? [
    ...result.data.observed.map(row => ({ date: row.date, value: row.detections, kind: 'Observado' })),
    ...result.data.predictions.map(row => ({ ...row, value: row.estimate, kind: 'Previsto' })),
  ] : []);
  const chart = $derived(rows.map(row => ({
    label: (result.data.frequency === 'month' ? monthLabel : dayLabel).format(fromDate(row.date)),
    detail: displayDate(row.date, result.data.frequency) + ' · ' + row.kind,
    value: row.value,
  })));
  const mapPoints = $derived.by(() => {
    if (!result || result.bounds !== bounds || result.country !== country || result.sensor !== sensor ||
        !result.data.observed.some(row => row.detections > 0)) return noPoints;
    const params = new URLSearchParams({
      country, sensor,
      start_date: result.data.observed[0].date,
      end_date: result.data.reference_year + '-12-31',
      clip: (bounds ?? mapLimits).flat().join(','),
    });
    if (result.revision) params.set('v', result.revision);
    return { tileQuery: params.toString() };
  });

  function displayDate(date, frequency) {
    return (frequency === 'month' ? monthLabel : formatDate).format(fromDate(date));
  }

  async function loadModels() {
    catalogueError = false;
    try {
      const response = await fetch('/api/forecast/models', { signal: controller.signal });
      if (!response.ok) throw new Error();
      const data = await response.json();
      const defaults = data.models[data.default_model];
      horizon = defaults.default_horizon;
      model = data.default_model;
      models = data.models;
    } catch {
      if (!controller.signal.aborted) catalogueError = true;
    }
  }

  async function generate(event) {
    event.preventDefault();
    if (loading) return;
    const filters = { model, country, sensor, horizon };
    const params = new URLSearchParams(filters);
    if (year) params.set('year', year);
    const region = bounds;
    if (region) params.set('bbox', region.flat().join(','));
    drawing = false;
    error = '';
    loading = true;
    try {
      const response = await fetch('/api/forecast?' + params, { signal: controller.signal });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error?.message);
      if (!Array.isArray(data.observed) || !data.observed.length || !Array.isArray(data.predictions)) {
        throw new Error('A resposta do Previsor está incompleta.');
      }
      result = { ...filters, data, bounds: region, revision: response.headers.get('ETag') };
    } catch (cause) {
      if (!controller.signal.aborted) error = cause.message || 'Não foi possível gerar a previsão. Tente novamente.';
    } finally {
      loading = false;
    }
  }

  async function selectArea(area) {
    bounds = area;
    drawing = false;
    await tick();
    form?.requestSubmit();
  }

  function exportCsv() {
    const { data, country, sensor, bounds } = result;
    downloadCsv('previa-previsor-' + data.model + '-' + data.reference_year + '.csv', csvText([
      ['data_utc', 'tipo', 'focos', 'limite_inferior', 'limite_superior', 'modelo', 'ano_referencia', 'pais', 'sensor', 'oeste', 'sul', 'leste', 'norte'],
      ...rows.map(row => [row.date, row.kind, row.value, row.lower, row.upper, data.model, data.reference_year,
        country, sensor, ...(bounds?.flat() ?? [null, null, null, null])]),
    ]));
  }

  onMount(() => {
    loadModels();
    return () => controller.abort();
  });
</script>

<section class="forecast" aria-labelledby="forecast-title">
  <header>
    <h1 id="forecast-title">Previsor</h1>
    <p>Veja os focos observados e os previstos para o país ou a área selecionada no mapa.</p>
  </header>

  {#if catalogueError}
    <div class="card panel">
      <p role="alert">Não foi possível carregar os modelos.</p>
      <button type="button" class="button button-outline" onclick={loadModels}>Tentar novamente</button>
    </div>
  {:else if spec}
    <form class="card panel" bind:this={form} onsubmit={generate} aria-label="Filtros da previsão">
      <fieldset disabled={loading}>
        <label>Modelo
          <select class="data-control" bind:value={model} onchange={event => { horizon = models[event.currentTarget.value].default_horizon; }}>
            {#each Object.entries(models) as [key, item] (key)}
              <option value={key}>{item.name}</option>
            {/each}
          </select>
        </label>
        <label>Área de interesse
          <select class="data-control" bind:value={country} onchange={() => { year = ''; }}>
            {#each Object.entries(activityCountries) as [key, name] (key)}<option value={key}>{name}</option>{/each}
          </select>
        </label>
        <label>Sensor
          <select class="data-control" bind:value={sensor} onchange={() => { year = ''; }}>
            {#each Object.entries(sensors) as [key, name] (key)}<option value={key}>{name}</option>{/each}
          </select>
        </label>
        {#if years.length > 1}
          <label>Ano observado
            <select class="data-control" bind:value={year}>
              <option value="">Mais recente</option>
              {#each [...years].reverse() as option (option)}<option value={option}>{option}</option>{/each}
            </select>
          </label>
        {/if}
        <label>Horizonte ({spec.frequency === 'month' ? 'meses' : 'dias'})
          <input class="data-control horizon" type="number" min="1" max={spec.max_horizon} bind:value={horizon} required />
        </label>
        <button type="submit" class="button button-primary">{loading ? 'Calculando…' : 'Gerar previsão'}</button>
      </fieldset>
      <p>{spec.description}</p>
      {#if loading}<p class="sr-only" role="status">Consultando a previsão.</p>{/if}
      {#if error}<p role="alert">{error}</p>{/if}
    </form>
    <section class="card panel" aria-labelledby="forecast-map-title">
      <div class="result-heading">
        <h2 id="forecast-map-title">Área da previsão</h2>
        <div class="map-controls">
          <button type="button" class="button button-outline" disabled={loading} aria-pressed={drawing}
            onclick={() => { drawing = !drawing; }}>{drawing ? 'Cancelar desenho' : 'Selecionar área no mapa'}</button>
          {#if bounds}
            <button type="button" class="button button-outline" disabled={loading} onclick={() => selectArea(null)}>Remover seleção</button>
          {/if}
        </div>
      </div>
      {#if drawing}
        <p role="status">Arraste no mapa para delimitar a área e gerar a previsão.</p>
      {:else if bounds}
        <p>Área selecionada no mapa · {activityCountries[country]}</p>
      {/if}
      <div class="map">
        <FireMap id="forecast-area" title="Mapa da área da previsão" region="world" bounds={drawing ? mapLimits : bounds ?? mapLimits}
          selectableBounds={mapLimits} selectionBounds={bounds} onAreaSelect={drawing ? selectArea : undefined}
          points={mapPoints} mode="heat" fill />
      </div>
      {#if mapPoints !== noPoints}<MapLegend mode="heat" heatLabel="Concentração de focos observados no período do gráfico" />{/if}
    </section>
  {:else}
    <p role="status">Carregando modelos…</p>
  {/if}

  {#if result}
    {@const data = result.data}
    <section class="card panel" aria-labelledby="results-title" aria-busy={loading}>
      <div class="result-heading">
        <div>
          <h2 id="results-title">Focos observados e previstos {data.frequency === 'month' ? 'por mês' : 'por dia'}</h2>
          <p>{models[data.model].name} · {activityCountries[result.country]} · {sensors[result.sensor]} · Ano observado {data.reference_year}{result.bounds ? ' · Área delimitada no mapa' : ''}</p>
        </div>
        {#if chart.length}<button type="button" class="button button-outline" onclick={exportCsv}>Exportar CSV</button>{/if}
      </div>
      {#if data.status === 'no_detections'}
        <p role="status">Nenhum foco registrado no recorte para gerar uma previsão.</p>
      {:else if data.mae != null}
        <p>Erro absoluto médio retrospectivo de {formatMetric.format(data.mae)} focos por dia em {data.evaluation_windows} janelas.</p>
      {/if}
      <div class="chart-key">
        <span>Observado</span>
        {#if data.predictions.length}<span class="projected">Previsto</span>{/if}
      </div>
      <ActivityTrend data={chart} title="Focos observados e previstos" projectedFrom={data.predictions.length ? data.observed.length : undefined} wide roomy />
      <details>
        <summary>Ver valores observados e previstos</summary>
        <div class="table-wrap">
          <table>
            <thead><tr>
              <th scope="col">{data.frequency === 'month' ? 'Mês' : 'Data (UTC)'}</th>
              <th scope="col">Tipo</th>
              <th scope="col">Focos</th>
              {#if data.mae != null}<th scope="col">Faixa empírica</th>{/if}
            </tr></thead>
            <tbody>
              {#each rows as row (row.date)}
                <tr>
                  <th scope="row">{displayDate(row.date, data.frequency)}</th>
                  <td>{row.kind}</td>
                  <td>{formatCount.format(row.value)}</td>
                  {#if data.mae != null}<td>{row.lower == null ? '—' : formatCount.format(row.lower) + ' a ' + formatCount.format(row.upper)}</td>{/if}
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  {/if}
</section>

<style>
  .forecast, .panel { display: grid; gap: 14px; min-width: 0; }
  .forecast { padding: var(--workspace-inset); }
  .panel { padding: var(--panel-padding); }
  h1 { font: 700 var(--workspace-heading)/1 var(--heading); }
  h2 { font: 650 1.6rem/1.12 var(--heading); }
  header p { margin-top: 6px; }
  p, label { color: var(--muted); font-size: .88rem; }
  fieldset, .result-heading { display: flex; flex-wrap: wrap; gap: 10px; min-width: 0; align-items: end; }
  fieldset { border: 0; margin: 0; padding: 0; }
  label { display: grid; gap: 5px; min-width: 0; }
  select { max-width: 100%; }
  .horizon { width: 7rem; }
  .result-heading { justify-content: space-between; }
  .map { height: clamp(260px, 42vh, 440px); overflow: hidden; border-radius: var(--control-radius); }
  .map-controls, .chart-key { display: flex; flex-wrap: wrap; gap: 10px; }
  .chart-key { color: var(--muted); font-size: .85rem; }
  .chart-key span { display: inline-flex; align-items: center; gap: 6px; }
  .chart-key span::before { content: ''; width: 18px; border-top: 3px solid var(--heat); }
  .chart-key .projected::before { border-top: 3px dashed var(--accent); }
  .panel > button { justify-self: start; }
  summary { cursor: pointer; }
  .table-wrap { overflow-x: auto; }
  table { width: 100%; margin-top: 8px; border-collapse: collapse; }
  th, td { padding: 8px; border-bottom: 1px solid var(--border); text-align: left; }
</style>
