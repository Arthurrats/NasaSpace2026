<script>
  import ChartView from './ChartView.svelte';
  let { charts = [], limit, format } = $props();

  function modeFor(spec) {
    if (format === '3d') return spec.type === 'trend' && spec.projected_from == null ? 'ridge' : '3d';
    if (spec.type === 'trend') {
      if (spec.projected_from != null) return 'line';
      return spec.title.includes('Média móvel') ? 'area' : 'line';
    }
    if (spec.points.length === 1) return 'columns';
    if (spec.metric === 'total_frp_mw') return '3d';
    if (spec.metric === 'frp_mw') return 'columns';
    if (spec.metric === 'matches') return 'points';
    return 'bars';
  }
</script>

{#if charts.some(spec => spec.points.length)}
  <div class="charts">
    {#each charts as spec, index (index)}
      {#if spec.points.length}
        <ChartView {spec} {limit} mode={modeFor(spec)} />
      {/if}
    {/each}
  </div>
{/if}

<style>
  .charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 360px), 1fr)); gap: 12px; align-items: start; }
</style>
