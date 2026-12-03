<script>
  let { rows } = $props();
  const formatMonth = new Intl.DateTimeFormat('pt-BR', { month: 'short', timeZone: 'UTC' });
  const formatAxis = new Intl.NumberFormat('pt-BR', { notation: 'compact', maximumFractionDigits: 1 });
  const formatCount = new Intl.NumberFormat('pt-BR');
  const sensors = [
    { id: 'MODIS', color: 'var(--heat)' },
    { id: 'VIIRS', color: 'var(--accent)' },
  ];

  const monthly = $derived.by(() => {
    const months = new Map();
    for (const { month, sensor, detections } of rows) {
      if (!months.has(month)) months.set(month, { MODIS: 0, VIIRS: 0 });
      months.get(month)[sensor] = detections;
    }
    return [...months].sort(([a], [b]) => a.localeCompare(b)).map(([month, counts]) => ({
      month,
      label: formatMonth.format(new Date(month + '-01T00:00:00Z')).replace('.', ''),
      counts,
      total: counts.MODIS + counts.VIIRS,
    }));
  });
  const peak = $derived(Math.max(0, ...monthly.map(row => row.total)));
  const axisMax = $derived(Math.max(1, ...monthly.flatMap(row => [row.counts.MODIS, row.counts.VIIRS])));
  const ticks = $derived([...new Set([0, Math.round(axisMax / 3), Math.round(axisMax * 2 / 3), axisMax])]);
  let selectedMonth = $state('');
  const selected = $derived(monthly.find(row => row.month === selectedMonth) ?? monthly.find(row => row.total === peak));
  const left = 47;
  const right = 352;
  const top = 14;
  const bottom = 158;
  const step = $derived((right - left) / Math.max(1, monthly.length));
  const barWidth = $derived(Math.min(18, step * .35));
  const y = value => bottom - value / axisMax * (bottom - top);
</script>

{#if peak > 0}
  <svg class="chart" viewBox="0 0 360 184" role="img" aria-label="Detecções mensais por sensor, em barras lado a lado">
    <desc>{monthly.map(({ month, counts }) => month + ' · ' + sensors.map(({ id }) => id + ' ' + formatCount.format(counts[id])).join(', ')).join('. ')}</desc>
    {#each ticks as tick (tick)}
      <line x1={left} x2={right} y1={y(tick)} y2={y(tick)} />
      <text x={left - 7} y={y(tick) + 3} text-anchor="end">{formatAxis.format(tick)}</text>
    {/each}
    {#each monthly as { month, label, counts }, index (month)}
      {@const center = left + step * (index + .5)}
      {#if selected.month === month}
        <rect class="selected" x={center - step / 2} y={top} width={step} height={bottom - top} rx="3" />
      {/if}
      <g>
        <title>{month} · {sensors.map(({ id }) => id + ' ' + formatCount.format(counts[id])).join(' · ')}</title>
        {#each sensors as { id, color }, sensorIndex (id)}
          <rect x={center + (sensorIndex ? 1 : -barWidth - 1)} y={y(counts[id])} width={barWidth} height={bottom - y(counts[id])} fill={color} />
        {/each}
      </g>
      <text x={center} y={bottom + 17} text-anchor="middle">{label}</text>
    {/each}
  </svg>
  <div class="month-details">
    <label>Mês
      <select class="data-control" value={selected.month} onchange={event => { selectedMonth = event.currentTarget.value; }}>
        {#each monthly as { month, label } (month)}
          <option value={month}>{label} {month.slice(0, 4)}</option>
        {/each}
      </select>
    </label>
    <ul class="legend" aria-label="Detecções no mês selecionado">
      {#each sensors as { id, color } (id)}
        <li><span style:background={color}></span>{id} <strong>{formatCount.format(selected.counts[id])}</strong></li>
      {/each}
    </ul>
  </div>
{:else}
  <p class="empty-state">Sem detecções no período selecionado.</p>
{/if}

<style>
  line { stroke: var(--border-strong); stroke-dasharray: 3 4; }
  .selected { fill: var(--indicator); opacity: .12; }
  .month-details, label { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .month-details { justify-content: space-between; margin: 0 var(--panel-padding); }
  label { color: var(--muted); font-size: .8rem; }
  select { min-height: 32px; }
  .legend { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; margin: 0; padding: 0; color: var(--muted); font-size: .75rem; list-style: none; }
  .legend li { display: flex; align-items: center; gap: 5px; }
  .legend span { width: 8px; height: 8px; border-radius: 2px; }
</style>
