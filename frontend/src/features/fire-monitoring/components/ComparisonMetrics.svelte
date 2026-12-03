<script>
  import { compareValues, regionMetrics } from '../data/comparison.js';

  let { areas, filters, labels } = $props();
  const id = $props.id();
  const number = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });
  const percent = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 });
  const date = new Intl.DateTimeFormat('pt-BR', { timeZone: 'UTC', dateStyle: 'short' });
  const values = $derived(areas.map((area, index) => {
    const { startDate, endDate } = filters[index];
    return regionMetrics(area, (Date.parse(endDate) - Date.parse(startDate)) / 86_400_000 + 1);
  }));
  const indicators = [
    { key: 'detections', name: 'Focos detectados', unit: ' focos', share: true },
    { key: 'density', name: 'Densidade de focos', detail: 'Por 1.000 km²', unit: ' focos' },
    { key: 'daily', name: 'Média diária', detail: 'Inclui dias com zero focos', unit: ' focos/dia' },
    { key: 'activeDays', name: 'Dias com detecções', unit: ' dias' },
    { key: 'peak', name: 'Maior contagem em um dia', unit: ' focos' },
    { key: 'power', name: 'Soma da potência radiativa (FRP)', unit: ' MW', share: true },
    { key: 'median', name: 'Potência mediana por detecção', unit: ' MW' },
    { key: 'coverage', name: 'Detecções com FRP válida', unit: '%', points: true },
  ];
</script>

<section class="card metrics" aria-labelledby={id}>
  <h2 {id}>Indicadores lado a lado</h2>
  <p>As participações de focos e potência usam a soma dos dois recortes. As diferenças relativas indicam a base para cada comparação.</p>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex (Enable keyboard scrolling when the table overflows.) -->
  <div class="table-scroll" role="region" aria-labelledby={id} tabindex="0">
    <table>
      <thead>
        <tr>
          <th scope="col">Indicador</th>
          {#each areas as area, index (index)}
            <th scope="col">
              {labels[index]}<small>{area.type}{#if area.context} · {area.context}{/if}{#if !area.summary} · Fora do acervo{/if}</small>
            </th>
          {/each}
          <th scope="col">Diferença</th>
        </tr>
      </thead>
      <tbody>
        {#each indicators as indicator (indicator.key)}
          {@const pair = values.map(value => value[indicator.key])}
          {@const comparison = compareValues(pair)}
          {@const sum = pair[0] + pair[1]}
          <tr>
            <th scope="row">{indicator.name}{#if indicator.detail}<small>{indicator.detail}</small>{/if}</th>
            {#each pair as value, index (index)}
              <td>
                {#if Number.isFinite(value)}
                  <strong>{number.format(value)}{indicator.unit}</strong>
                  {#if comparison && !comparison.tied}
                    <small class:higher={comparison.higher === index}>{comparison.higher === index ? 'Maior' : 'Menor'}</small>
                  {/if}
                  {#if indicator.share && comparison && sum > 0}
                    {@const share = value / sum}
                    <small>{percent.format(share)} da soma</small>
                    <div class="share" aria-hidden="true"><span style:width={share * 100 + '%'}></span></div>
                  {/if}
                  {#if indicator.key === 'peak' && values[index].peakDate}
                    <small>{date.format(Date.parse(values[index].peakDate))}</small>
                  {/if}
                {:else}
                  <span class="muted">Sem dados</span>
                {/if}
              </td>
            {/each}
            <td class="difference">
              {#if !comparison}
                <span class="muted">Indisponível</span>
              {:else if comparison.tied}
                <span class="muted">Valores iguais</span>
              {:else if indicator.points}
                <strong>{number.format(comparison.gap)} p.p.</strong>
              {:else}
                <strong>{number.format(comparison.gap)}{indicator.unit}</strong>
                {#if comparison.above === null}
                  <small>Menor valor é zero</small>
                {:else}
                  <small>Maior: {percent.format(comparison.above)} acima do menor</small>
                {/if}
                <small>Menor: {percent.format(comparison.below)} abaixo do maior</small>
              {/if}
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
</section>

<style>
  .metrics { display: grid; gap: 8px; min-width: 0; padding: var(--panel-padding); }
  h2 { font-size: 1.2rem; }
  p, small, .muted { color: var(--muted); font-size: .82rem; }
  small { display: block; margin-top: 4px; font-weight: 400; }
  .higher { color: var(--indicator); font-weight: 700; }
  .table-scroll { overflow-x: auto; padding: 2px; }
  table { width: 100%; min-width: 590px; table-layout: fixed; border-collapse: collapse; }
  th, td { padding: 10px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; overflow-wrap: anywhere; }
  tr:last-child > * { border-bottom: 0; }
  td, th { font-size: .88rem; }
  td strong { font-variant-numeric: tabular-nums; }
  .difference { background: var(--surface-raised); }
  .share { height: 5px; max-width: 155px; margin-top: 5px; border-radius: 999px; background: var(--background); }
  .share span { display: block; height: 100%; border-radius: inherit; background: var(--accent); }
</style>
