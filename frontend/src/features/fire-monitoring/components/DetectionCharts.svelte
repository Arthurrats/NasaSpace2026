<script>
  import { BarChart3, CalendarDays, ChartScatter, PieChart } from '@lucide/svelte';
  import Skeleton from '../../../components/Skeleton.svelte';
  import DetectionHeatmap from './DetectionHeatmap.svelte';
  import FrpScatterChart from './FrpScatterChart.svelte';
  import MonthlySensorChart from './MonthlySensorChart.svelte';

  let { summary, loading } = $props();
  const daily = $derived(summary?.series?.day ?? []);
  const total = $derived(summary?.total_detections ?? 0);
  const samples = $derived(summary?.frp_distribution?.samples);
  const coverage = $derived(total > 0 && Number.isInteger(samples) && samples >= 0 && samples <= total ? samples / total : null);
  const formatCount = new Intl.NumberFormat('pt-BR');
  const formatPercent = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 });
</script>

<section class="detection-charts" aria-labelledby="detection-charts-title" aria-busy={loading}>
  <h2 id="detection-charts-title">Perfil das detecções</h2>
  <div class="chart-grid">
    {#if loading}
      {#each Array(4) as _}
        <article class="card placeholder" aria-hidden="true">
          <Skeleton width="min(60%, 16rem)" />
          <Skeleton width="min(82%, 21rem)" height=".8rem" />
          <Skeleton height="clamp(140px, 20vw, 235px)" />
        </article>
      {/each}
    {:else}
      <article class="card" aria-labelledby="sensor-month-title">
        <header>
          <h3 id="sensor-month-title"><BarChart3 size={17} aria-hidden="true" /> Detecções mensais por sensor</h3>
          <p>Compare MODIS e VIIRS lado a lado. Selecione um mês para ver as contagens.</p>
        </header>
        <MonthlySensorChart rows={summary.monthly_comparison.sensor} />
      </article>

      <article class="card" aria-labelledby="frp-coverage-title">
        <header>
          <h3 id="frp-coverage-title"><PieChart size={17} aria-hidden="true" /> Detecções com potência medida</h3>
          <p>Focos com uma medição válida de potência radiativa do fogo (FRP).</p>
        </header>
        {#if coverage !== null}
          <div class="coverage">
            <div class="coverage-total" aria-hidden="true">
              <strong>{formatPercent.format(coverage)}</strong><span>dos focos com medição válida</span>
            </div>
            <div class="coverage-track" aria-hidden="true"><div style:width={coverage * 100 + '%'}></div></div>
            <ul aria-label="Cobertura de potência radiativa">
              <li><span class="swatch valid" aria-hidden="true"></span><span>Com FRP válida</span><strong>{formatCount.format(samples)}</strong><small>{formatPercent.format(coverage)}</small></li>
              <li><span class="swatch missing" aria-hidden="true"></span><span>Sem FRP válida</span><strong>{formatCount.format(total - samples)}</strong><small>{formatPercent.format(1 - coverage)}</small></li>
            </ul>
          </div>
        {:else}
          <p class="empty-state">Sem dados de cobertura de FRP no período selecionado.</p>
        {/if}
      </article>

      <article class="card" aria-labelledby="weekday-month-title">
        <header>
          <h3 id="weekday-month-title"><CalendarDays size={17} aria-hidden="true" /> Focos por mês e dia da semana</h3>
          <p>Cada célula mostra a média de focos para aquele dia da semana no mês. Dias com zero focos entram na média.</p>
        </header>
        <DetectionHeatmap days={daily} />
      </article>

      <article class="card" aria-labelledby="frp-scatter-title">
        <header>
          <h3 id="frp-scatter-title"><ChartScatter size={17} aria-hidden="true" /> Focos e potência por dia</h3>
          <p>Cada ponto é um dia. Mais à direita indica mais focos e mais acima indica maior soma de potência (MW).</p>
        </header>
        <FrpScatterChart days={daily} />
      </article>
    {/if}
  </div>
</section>

<style>
  .detection-charts { display: grid; gap: 14px; margin: 30px 0; container-type: inline-size; }
  h2 { font: 700 1.8rem/1.1 var(--heading); }
  .chart-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--workspace-gap); }
  .chart-grid > article { min-width: 0; padding-bottom: 12px; }
  .chart-grid > .placeholder { display: grid; gap: 8px; padding: 12px 14px; }
  header { display: grid; gap: 5px; padding: var(--panel-padding); padding-bottom: 12px; }
  h3 { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 1.08rem; font-weight: 670; }
  h3 :global(svg) { color: var(--indicator); }
  header p { color: var(--muted); font-size: .875rem; line-height: 1.5; }
  article :global(.empty-state) { padding: 18px 14px; color: var(--muted); font-size: .85rem; }
  .coverage { display: grid; gap: 14px; padding: 10px var(--panel-padding); }
  .coverage-total { display: flex; flex-wrap: wrap; align-items: baseline; gap: 5px 9px; }
  .coverage-total strong { font: 700 clamp(1.65rem, 3vw, 2.6rem)/1 var(--heading); }
  .coverage-total span { color: var(--muted); font-size: .85rem; }
  .coverage-track { height: 14px; overflow: hidden; border-radius: 999px; background: var(--heat); }
  .coverage-track div { height: 100%; background: var(--accent); }
  ul { display: grid; gap: 10px; margin: 0; padding: 0; list-style: none; }
  li { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 2px 6px; font-size: .85rem; }
  li strong, li small { font-variant-numeric: tabular-nums; }
  li small { grid-column: 3; text-align: right; color: var(--muted); font-size: .7rem; }
  .swatch { width: 8px; height: 8px; border-radius: 2px; }
  .valid { background: var(--accent); }
  .missing { background: var(--heat); }

  @container (max-width: 600px) { .chart-grid { grid-template-columns: minmax(0, 1fr); } }
</style>
