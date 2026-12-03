<script>
  let { areas, filters, labels } = $props();
  const id = $props.id();
  const number = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
  const month = new Intl.DateTimeFormat('pt-BR', { month: 'short', timeZone: 'UTC' });
  const months = Array.from({ length: 12 }, (_, index) => '2025-' + String(index + 1).padStart(2, '0'));
  const categories = [
    { title: 'Focos por sensor', source: 'by_sensor', key: 'sensor', metric: 'detections', unit: 'focos',
      entries: [['MODIS', 'MODIS'], ['VIIRS', 'VIIRS']] },
    { title: 'Confiança das detecções', source: 'by_intensity', key: 'intensity', metric: 'detections', unit: 'focos',
      entries: [['high', 'Alta'], ['medium', 'Média'], ['low', 'Baixa']] },
    { title: 'Focos por turno', source: 'by_daynight', key: 'period', metric: 'detections', unit: 'focos',
      entries: [['day', 'Dia'], ['night', 'Noite'], ['unknown', 'Sem identificação']] },
    { title: 'Potência radiativa por sensor', source: 'by_sensor', key: 'sensor', metric: 'frp_mw', unit: 'MW',
      entries: [['MODIS', 'MODIS'], ['VIIRS', 'VIIRS']] },
  ];

  function includesMonth(period, key) {
    return key >= period.startDate.slice(0, 7) && key <= period.endDate.slice(0, 7);
  }

  function valuesFor(chart, key) {
    return areas.map(({ summary }, index) => {
      if (!summary || (chart.key === 'month' && !includesMonth(filters[index], key))) return null;
      if (chart.metric === 'frp_mw' && !(summary.frp_distribution?.samples > 0)) return null;
      return summary[chart.source]?.find(row => row[chart.key] === key)?.[chart.metric] ?? 0;
    });
  }

  const charts = $derived([
    { title: 'Focos por mês', source: 'by_month', key: 'month', metric: 'detections', unit: 'focos',
      entries: months.filter(key => filters.some(period => includesMonth(period, key)))
        .map(key => [key, month.format(Date.parse(key + '-01'))]) },
    ...categories,
  ].map(chart => {
    const rows = chart.entries.map(([key, label]) => ({ key, label, values: valuesFor(chart, key) }));
    return { ...chart, rows, max: Math.max(1, ...rows.flatMap(row => row.values)) };
  }));
</script>

<section class="charts" aria-labelledby={id}>
  <h2 {id}>Gráficos comparativos</h2>
  <ul class="legend">
    {#each labels as label, index (index)}
      <li class:second={index === 1}><i aria-hidden="true"></i>{label}</li>
    {/each}
  </ul>
  <div class="grid">
    {#each charts as chart (chart.title)}
      <article class="card chart-card" class:monthly={chart.key === 'month'}>
        <h3>{chart.title}</h3>
        <p>{chart.unit === 'MW' ? 'Soma em MW' : 'Contagem de focos'}{chart.key === 'month' ? ' nos dias selecionados' : ''}</p>
        <dl>
          {#each chart.rows as row (row.key)}
            <div class="row">
              <dt>{row.label}</dt>
              {#each row.values as value, index (index)}
                <dd class:second={index === 1}>
                  <span class="sr-only">{labels[index]} </span>
                  <span class="track" aria-hidden="true"><i style:width={value / chart.max * 100 + '%'}></i></span>
                  <span>{value === null ? '—' : number.format(value)}</span>
                  {#if value === null}<span class="sr-only">Sem dados para este recorte</span>{/if}
                </dd>
              {/each}
            </div>
          {/each}
        </dl>
      </article>
    {/each}
  </div>
</section>

<style>
  .charts, .grid, dl { display: grid; gap: 12px; min-width: 0; }
  .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .chart-card { padding: var(--panel-padding); }
  .monthly { grid-column: 1 / -1; }
  .monthly dl { grid-template-columns: repeat(auto-fit, minmax(min(100%, 185px), 1fr)); }
  h3 { font-size: 1.08rem; }
  p, dt { color: var(--muted); font-size: .84rem; }
  dl { margin: 12px 0 0; }
  dt { font-weight: 650; }
  .row { display: grid; gap: 4px; }
  dd { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 8px; margin: 0; font-size: .82rem; font-variant-numeric: tabular-nums; }
  .legend { display: flex; flex-wrap: wrap; gap: 8px 18px; list-style: none; padding: 0; margin: 0; }
  li { display: flex; align-items: center; gap: 6px; font-size: .85rem; }
  .track { display: block; background: var(--surface-raised); }
  i { display: block; background: var(--heat); }
  .second i { background: var(--accent); }
  .track, i { height: 7px; border-radius: 4px; }
  li i { width: 12px; flex: none; }
  @media (max-width: 720px) { .grid { grid-template-columns: minmax(0, 1fr); } }
</style>
