<script>
  import { onDestroy } from 'svelte';
  import FireMap from '../features/fire-monitoring/components/FireMap.svelte';
  import ComparisonMetrics from '../features/fire-monitoring/components/ComparisonMetrics.svelte';
  import ComparisonCharts from '../features/fire-monitoring/components/ComparisonCharts.svelte';
  import MapLegend from '../features/fire-monitoring/components/MapLegend.svelte';
  import PeriodFields from '../features/fire-monitoring/components/PeriodFields.svelte';
  import TerritorySearch from '../features/fire-monitoring/components/TerritorySearch.svelte';
  import { compareRegion } from '../features/fire-monitoring/data/comparison.js';
  import { regions } from '../features/fire-monitoring/data/demo.js';
  import { countriesQuery } from '../features/fire-monitoring/data/summary.js';
  import { countryCode, countryName } from '../features/fire-monitoring/data/territories.js';
  import { periodLabel } from '../features/fire-monitoring/data/timeline.js';

  let { historical = false } = $props();
  const id = $props.id();
  const areaLimits = regions.southAmerica.bounds;
  const noPoints = [];
  const sensors = { all: 'MODIS + VIIRS', modis: 'MODIS', viirs: 'VIIRS' };
  const choices = $derived(($countriesQuery.data ?? []).map(country => ({
    ...country, code: countryCode(country.iso3), label: countryName(country.iso3) ?? country.name,
  })));
  let sides = $state.raw([{}, {}]);
  let sensor = $state('all');
  let startDate = $state('2025-01-01');
  let endDate = $state('2025-12-31');
  let firstStart = $state('2025-01-01');
  let firstEnd = $state('2025-06-30');
  let secondStart = $state('2025-07-01');
  let secondEnd = $state('2025-12-31');
  let result = $state.raw(null);
  let loading = $state(false);
  let error = $state('');
  let tileError = $state(false);
  let pending;

  function setSide(index, value) {
    sides = sides.map((side, position) => position === index ? value : side);
  }

  function selectedRegion(side, label) {
    if (side.drawing) return side.area && { area: side.area, label };
    const territory = side.territory;
    const code = territory?.code?.toUpperCase();
    const country = territory?.kind === 'country' && choices.find(item => item.code === code);
    if (country) return { country, boundary: territory };
    if (!territory) return null;
    const outsideArchive = Boolean(code && choices.length && !choices.some(item => item.code === code));
    return { territory, outsideArchive };
  }

  async function compare(event) {
    event.preventDefault();
    if (pending) return;
    const pair = historical
      ? [selectedRegion(sides[0], 'Área desenhada')]
      : sides.map((side, index) => selectedRegion(side, 'Área desenhada ' + (index + 1)));
    if (pair.some(region => !region)) {
      error = historical ? 'Selecione uma região para comparar os períodos.' : 'Selecione as duas regiões para comparar.';
      return;
    }
    const filters = historical
      ? [{ sensor, startDate: firstStart, endDate: firstEnd }, { sensor, startDate: secondStart, endDate: secondEnd }]
      : Array.from({ length: 2 }, () => ({ sensor, startDate, endDate }));
    const controller = new AbortController();
    pending = controller;
    loading = true;
    error = '';
    tileError = false;
    try {
      const areas = await Promise.all(filters.map((period, index) =>
        compareRegion(pair[historical ? 0 : index], period, controller.signal)));
      if (!controller.signal.aborted) {
        const labels = areas.map((area, index) => historical
          ? 'Período ' + (index + 1) + ' · ' + periodLabel(filters[index].startDate, filters[index].endDate)
          : area.name);
        result = { areas, filters, labels };
      }
    } catch {
      if (!controller.signal.aborted) {
        error = 'Não foi possível concluir a comparação. Tente novamente.';
        controller.abort();
      }
    } finally {
      if (pending === controller) {
        pending = undefined;
        loading = false;
      }
    }
  }

  onDestroy(() => pending?.abort());
</script>

<section class="comparison" aria-labelledby={id + '-title'}>
  <header>
    <h1 id={id + '-title'}>{historical ? 'Comparador histórico' : 'Comparar regiões'}</h1>
    <p>{historical ? 'Compare dois períodos de 2025 no mesmo território e com o mesmo sensor.' : 'Compare dois territórios no mesmo período e com o mesmo sensor.'}</p>
    <p>O acervo de 2025 cobre 12 países da América do Sul.</p>
  </header>
  <form class="card comparison-form" onsubmit={compare}>
    <div class:pair={!historical}>
      {#each historical ? sides.slice(0, 1) : sides as side, index (index)}
        <fieldset class="region">
          <legend>{historical ? 'Território' : 'Região ' + (index + 1)}</legend>
          {#if side.drawing}
            <p>Arraste no mapa para selecionar um retângulo.</p>
            <FireMap id={id + '-draw-' + index} title={'Selecionar área ' + (index + 1)}
              bounds={areaLimits} selectableBounds={areaLimits} points={noPoints} selectionBounds={side.area}
              onAreaSelect={area => setSide(index, { ...side, area })} />
            {#if side.area}<p role="status">Área selecionada. Arraste novamente para ajustar.</p>{/if}
          {:else}
            <TerritorySearch territory={side.territory} inlineSelection
              onSelect={territory => setSide(index, { ...side, territory })}
              onClear={() => setSide(index, { ...side, territory: null })} />
          {/if}
          <button type="button" class="button button-outline area-toggle"
            onclick={() => setSide(index, { ...side, drawing: !side.drawing })}>
            {side.drawing ? 'Buscar pelo nome' : 'Desenhar área no mapa'}
          </button>
        </fieldset>
      {/each}
    </div>
    {#if $countriesQuery.status === 'error'}
      <p role="status">Não foi possível carregar os países. <button type="button" class="button button-outline" onclick={() => countriesQuery.refresh()}>Tentar novamente</button></p>
    {/if}
    {#if historical}
      <div class="pair">
        <fieldset class="region"><legend>Período 1</legend><PeriodFields bind:start={firstStart} bind:end={firstEnd} /></fieldset>
        <fieldset class="region"><legend>Período 2</legend><PeriodFields bind:start={secondStart} bind:end={secondEnd} /></fieldset>
      </div>
    {/if}
    <div class="filters">
      <label>Sensor
        <select class="data-control" bind:value={sensor}>
          {#each Object.entries(sensors) as [value, label] (value)}<option {value}>{label}</option>{/each}
        </select>
      </label>
      {#if !historical}<PeriodFields bind:start={startDate} bind:end={endDate} />{/if}
      <button class="button button-primary" type="submit" disabled={loading}>{loading ? 'Comparando…' : 'Comparar'}</button>
    </div>
    {#if error}<p role="alert">{error}</p>{/if}
  </form>

  {#if result}
    <div class="results" aria-busy={loading}>
      <p role="status">{historical ? result.areas[0].name : periodLabel(result.filters[0].startDate, result.filters[0].endDate)} · {sensors[result.filters[0].sensor]}</p>
      <ComparisonMetrics areas={result.areas} filters={result.filters} labels={result.labels} />
      <ComparisonCharts {...result} />
      <h2>Mapas de concentração</h2>
      <div class="pair">
        {#each result.areas as area, index (index)}
          <article class="card result">
            <h3>{result.labels[index]}</h3>
            {#if !area.summary}<p>Fora da cobertura do acervo.</p>{/if}
            {#if area.summary?.total_detections === 0}<p>Nenhum foco detectado no recorte.</p>{/if}
            <div class="result-map">
              <FireMap id={id + '-result-' + index} title={'Concentração de focos · ' + result.labels[index]}
                bounds={area.bounds} points={area.points} mode="heat" territoryOutline={area.outline}
                territoryGeometry={area.geometry} onTileError={() => { tileError = true; }} fill />
            </div>
          </article>
        {/each}
      </div>
      <MapLegend mode="heat" heatLabel="Concentração de focos · escala de densidade ajustada ao zoom" />
      {#if tileError}<p role="status">Alguns blocos do mapa não carregaram.</p>{/if}
    </div>
  {/if}
</section>

<style>
  .comparison, .comparison-form, .results { display: grid; gap: 14px; min-width: 0; }
  .comparison { padding: var(--workspace-inset); }
  h1 { font: 700 var(--workspace-heading)/1 var(--heading); }
  header p, p, label { color: var(--muted); font-size: .875rem; }
  header p { margin-top: 6px; }
  .comparison-form, .result { padding: var(--panel-padding); }
  .pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--workspace-gap); }
  .region { display: grid; align-content: start; gap: 10px; min-width: 0; padding: 12px; border: 1px solid var(--border); border-radius: var(--control-radius); }
  legend { padding-inline: 5px; font-weight: 650; }
  label { display: grid; gap: 6px; }
  .area-toggle { justify-self: start; }
  .filters { display: flex; flex-wrap: wrap; align-items: end; gap: 10px; }
  .result { min-width: 0; }
  h3 { font-size: 1.12rem; }
  .result-map { height: clamp(200px, 25vw, 340px); margin-top: 10px; overflow: hidden; border-radius: var(--control-radius); }
  @media (max-width: 720px) { .pair { grid-template-columns: minmax(0, 1fr); } }
</style>
