<script>
  let { data: suppliedData = [], total } = $props();
  const data = $derived(Array.isArray(suppliedData) ? suppliedData : []);
  const maxValue = $derived(total > 0 ? total : Math.max(1, ...data.map(({ value }) => value)));
  const percent = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 });
</script>

{#if data.length}
  <ul class="metric-bars">
    {#each data as { id, label, value, display = value.toLocaleString('pt-BR') } (id ?? label)}
      <li>
        <div class="bar-label">
          <span>{label}</span>
          <div class="bar-values"><strong>{display}</strong>{#if total > 0}<small>{percent.format(value / total)}</small>{/if}</div>
        </div>
        <div class="bar-track" aria-hidden="true"><div style:width={(value / maxValue * 100) + '%'}></div></div>
      </li>
    {/each}
  </ul>
{:else}
  <p class="empty-state">Nenhuma detecção no período e filtros selecionados.</p>
{/if}

<style>
  .metric-bars { display: grid; gap: 12px; margin: 0; padding: 4px var(--panel-padding) 14px; list-style: none; }
  .bar-label { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 7px; font-size: .88rem; }
  .bar-label span { min-width: 0; overflow-wrap: anywhere; color: var(--muted); }
  .bar-label strong { flex: none; font-variant-numeric: tabular-nums; }
  .bar-values { display: flex; flex: none; align-items: baseline; gap: 8px; }
  .bar-values small { min-width: 3.8em; color: var(--muted); text-align: right; font-variant-numeric: tabular-nums; }
  .bar-track { height: 10px; overflow: hidden; border-radius: 999px; background: var(--background); }
  .bar-track div { height: 100%; border-radius: inherit; background: linear-gradient(90deg, var(--accent), var(--indicator)); transition: width 420ms ease; }
</style>
