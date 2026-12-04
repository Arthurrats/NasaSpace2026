<script>
  import ActivityTrend from '../fire-monitoring/components/ActivityTrend.svelte';
  import MetricBars from '../fire-monitoring/components/MetricBars.svelte';
  import ChartThree from './ChartThree.svelte';
  let { spec, limit, mode = 'bars' } = $props();
  const points = $derived(limit && spec.unit === 'detecções' && spec.type === 'bars'
    ? [...spec.points].sort((a, b) => b.value - a.value).slice(0, limit) : spec.points);
  const format = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 });
  const compact = new Intl.NumberFormat('pt-BR', { notation: 'compact', maximumFractionDigits: 1 });
  const shortLabel = label => /^\d{4}-\d{2}-\d{2}$/.test(label) ? label.slice(8) + '/' + label.slice(5, 7) : label;
  const trend = $derived(points.map(point => ({ ...point, label: shortLabel(point.label), detail: point.label })));
  const minimum = $derived(Math.min(0, ...points.map(point => point.value)));
  const maximum = $derived(Math.max(1, ...points.map(point => point.value)));
  const slotWidth = $derived(666 / points.length);
  const x = index => 56 + (index + .5) * slotWidth;
  const y = value => 205 - (value - minimum) * 180 / (maximum - minimum);
  const path = $derived(points.map((point, i) => (i ? 'L' : 'M') + x(i) + ',' + y(point.value)).join(' '));
  const estimated = i => spec.projected_from != null && i >= spec.projected_from;
</script>

<figure aria-label={spec.title}>
  <figcaption>
    <div><strong>{spec.title}</strong> <small>{spec.unit}</small></div>
  </figcaption>
  {#if mode === 'line'}
    <ActivityTrend data={trend} title={spec.title} unit={spec.unit} projectedFrom={spec.projected_from} wide />
  {:else if mode === 'bars' && minimum >= 0}
    <MetricBars data={points.map((point, i) => ({
      ...point, id: i, display: format.format(point.value) + (estimated(i) ? ' · estimado' : '')
    }))} />
  {:else if mode === '3d' || mode === 'ridge'}
    {#key mode}
      <ChartThree {points} title={spec.title} unit={spec.unit} projectedFrom={spec.projected_from} style={mode === 'ridge' ? 'ridge' : 'columns'} />
    {/key}
  {:else if mode === 'table'}
    <div class="table-wrap" tabindex="0" role="region" aria-label={spec.title}>
      <table>
        <thead><tr><th scope="col">Categoria</th><th scope="col">{spec.unit}</th></tr></thead>
        <tbody>
          {#each points as point, i}
            <tr><th scope="row">{point.label}{estimated(i) ? ' · estimado' : ''}</th><td>{format.format(point.value)}</td></tr>
          {/each}
        </tbody>
      </table>
    </div>
  {:else}
    <svg viewBox="0 0 744 240" role="img" aria-label={spec.title + ', ' + spec.unit}>
      <title>{spec.title}</title>
      {#each [minimum, (minimum + maximum) / 2, maximum] as tick}
        <line x1="55" x2="722" y1={y(tick)} y2={y(tick)} />
        <text x="49" y={y(tick) + 4} text-anchor="end">{compact.format(tick)}</text>
      {/each}
      {#if mode === 'area'}
        <path class="area" d={path + ' L' + x(points.length - 1) + ',' + y(0) + ' L' + x(0) + ',' + y(0) + ' Z'} />
        <path class="outline" d={path} />
      {/if}
      {#each points as point, i}
        {#if mode === 'points' || (mode === 'area' && points.length === 1)}
          <circle cx={x(i)} cy={y(point.value)} r={points.length > 50 ? 2 : 4} class:estimated={estimated(i)}>
            <title>{point.label} · {format.format(point.value)} {spec.unit}{estimated(i) ? ' · estimado' : ''}</title>
          </circle>
        {:else if mode === 'columns' || mode === 'bars'}
          <rect x={x(i) - Math.min(19, slotWidth * .38)} y={Math.min(y(0), y(point.value))} width={Math.min(38, slotWidth * .76)} height={Math.max(1, Math.abs(y(point.value) - y(0)))} rx="2" class:estimated={estimated(i)}>
            <title>{point.label} · {format.format(point.value)} {spec.unit}{estimated(i) ? ' · estimado' : ''}</title>
          </rect>
        {/if}
        {#if i % Math.max(1, Math.ceil(points.length / 6)) === 0}
          {@const label = shortLabel(point.label)}
          <text x={x(i)} y="226" text-anchor="middle">{label.length > 14 ? label.slice(0, 13) + '…' : label}</text>
        {/if}
      {/each}
    </svg>
    {#if spec.projected_from != null}<small>Os valores estimados aparecem em tom mais claro.</small>{/if}
  {/if}
</figure>

<style>
  figure { margin: 0; min-width: 0; display: grid; gap: 12px; padding: clamp(12px, 2vw, 18px); border: 1px solid var(--border); border-radius: 20px; background: var(--surface); }
  figcaption { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px 12px; }
  figcaption div { display: grid; gap: 3px; }
  small { color: var(--muted); }
  svg { width: 100%; max-height: 320px; }
  svg line { stroke: var(--border-strong); stroke-dasharray: 3 4; }
  svg text { fill: var(--muted); font-size: 11px; }
  svg circle, svg rect { fill: var(--accent); }
  svg .estimated { fill: var(--muted); }
  .area { fill: var(--accent); opacity: .23; }
  .outline { fill: none; stroke: var(--accent); stroke-width: 2.5; }
  .table-wrap { max-height: 280px; overflow: auto; }
  table { width: 100%; border-collapse: collapse; font-size: .82rem; }
  th, td { padding: 8px; border-bottom: 1px solid var(--border); text-align: left; }
  th[scope="row"] { font-weight: 400; }
</style>
