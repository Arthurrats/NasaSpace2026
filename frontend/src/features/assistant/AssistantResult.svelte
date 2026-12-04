<script>
  import ActivityTrend from '../fire-monitoring/components/ActivityTrend.svelte';
  import ToolCharts from './ToolCharts.svelte';
  import MetricBars from '../fire-monitoring/components/MetricBars.svelte';
  import { bars, comparisonTrend, describeQuery, formatNumber, metrics, table } from './presentation.js';

  let { result } = $props();
</script>

{#each result.views as view (view.source)}
  {@const query = result.queries[view.source - 1]}
  {@const reference = view.reference && result.queries[view.reference - 1]}
  {#if query}
    {@const scope = describeQuery(query)}
    {@const charts = view.show_charts === false ? [] : [
      ...(query.data.charts ?? []), ...(reference?.data.charts ?? [])
    ]}
    <section class="result-panel" aria-label={view.title}>
      <header>
        <h3>{view.title}</h3>
        {#if scope && !reference}<p>{scope}</p>{/if}
      </header>

      {#if view.component === 'metrics'}
        <dl class="metrics">
          {#each metrics(query) as [label, value] (label)}
            <div><dt>{label}</dt><dd>{value}</dd></div>
          {/each}
        </dl>
      {:else if view.component === 'bars' && !charts.length}
        {@const data = bars(query)}
        {@const shown = view.limit ? [...data].sort((a, b) => b.value - a.value).slice(0, view.limit) : data}
        {#if shown.length}<MetricBars data={shown} total={query.data.total_detections} />
          {#if shown.length < data.length}<p class="empty">{shown.length} maiores de {data.length} categorias.</p>{/if}
        {:else}<p class="empty">Sem registros no recorte.</p>{/if}
      {:else if view.component === 'trend' && (reference || !charts.length)}
        {@const series = comparisonTrend(query, reference)}
        {#if series.points.length}
          {#if series.referenceLabel}
            <ul class="series-legend" aria-label="Recortes comparados">
              <li>{series.primaryLabel}</li><li>{series.referenceLabel}</li>
            </ul>
          {/if}
          <ActivityTrend data={series.points} projectedFrom={series.projectedFrom} referenceLabel={series.referenceLabel} title={view.title} unit="detecções" wide />
        {:else}<p class="empty">Sem registros no recorte.</p>{/if}
      {:else if view.component === 'table'}
        {@const grid = table(query)}
        {#if grid.rows.length}
          <!-- svelte-ignore a11y_no_noninteractive_tabindex (Allow keyboard scrolling in wide tables.) -->
          <div class="table-wrap" role="region" aria-label={view.title} tabindex="0">
            <table>
              <thead><tr>{#each grid.headers as title (title)}<th scope="col">{title}</th>{/each}</tr></thead>
              <tbody>{#each grid.rows as row, index (index)}<tr>{#each row as cell}<td>{cell ?? '—'}</td>{/each}</tr>{/each}</tbody>
            </table>
          </div>
        {:else}<p class="empty">Sem registros no recorte.</p>{/if}
      {/if}

      <ToolCharts {charts} limit={view.limit} format={view.chart_format} />

      {#if query.tool === 'consultar_previsao'}
        <p class="empty">Estimativa exploratória baseada no histórico.{#if (view.component === 'trend' || charts.length) && query.data.predictions.length} A projeção aparece em linha tracejada.{/if}</p>
      {/if}
      {#if query.data.pagination}
        {@const page = query.data.pagination}
        <p class="empty">{formatNumber(query.data.data.length)} exibidos de {formatNumber(page.total)}{page.has_more ? ' · há mais registros' : ''}</p>
      {/if}
    </section>
  {/if}
{/each}

<ToolCharts charts={result.source_charts ?? []} />

{#if result.queries.length}
  <details class="sources">
    <summary>Consultas ao acervo ({result.queries.length})</summary>
    <ul>
      {#each result.queries as query, index (index)}
        <li><strong>{query.tool}</strong><code>{JSON.stringify(query.arguments)}</code></li>
      {/each}
    </ul>
  </details>
{/if}

<style>
  .result-panel { display: grid; gap: 12px; min-width: 0; padding-block: 8px; }
  header { display: grid; gap: 3px; }
  h3 { font-size: 1.3rem; }
  header p, .empty { margin: 0; color: var(--muted); font-size: .81rem; }
  .series-legend { display: flex; flex-wrap: wrap; gap: 8px 18px; margin: 0; padding: 0; list-style: none; font-size: .81rem; }
  .series-legend li { display: inline-flex; align-items: center; gap: 6px; }
  .series-legend li::before { content: ''; width: 16px; border-top: 2px solid var(--heat); }
  .series-legend li + li::before { border-color: var(--accent); border-top-style: dashed; }
  .metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 115px), 1fr)); gap: 8px; margin: 0; }
  .metrics div { display: grid; gap: 5px; padding-block: 4px; }
  dt { color: var(--muted); font-size: .77rem; }
  dd { margin: 0; color: var(--text); font-weight: 750; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
  .table-wrap { overflow: auto; }
  table { width: 100%; border-collapse: collapse; text-align: left; font-size: .82rem; white-space: nowrap; }
  th, td { padding: 8px 12px 8px 0; border-bottom: 1px solid var(--border); }
  th { color: var(--muted); }
  .sources { min-width: 0; color: var(--muted); font-size: .78rem; }
  summary { cursor: pointer; }
  .sources ul { display: grid; gap: 7px; margin: 8px 0 0; padding-left: 20px; }
  .sources code { display: block; white-space: normal; overflow-wrap: anywhere; }
</style>
