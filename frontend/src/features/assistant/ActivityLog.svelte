<script>
  import { Activity, Check, ChevronDown, CircleAlert, CircleDot } from '@lucide/svelte';

  let { events = [], live = false } = $props();
  const steps = $derived.by(() => {
    const rows = new Map();
    const open = new Map();
    for (const [index, event] of events.entries()) {
      if (!event.stage || !event.status || event.phase === 'plan_ready') continue;
      const key = event.step_id ?? (event.status === 'running' ? index : open.get(event.stage) ?? index);
      if (event.status === 'running') open.set(event.stage, key);
      else open.delete(event.stage);
      const before = rows.get(key);
      rows.set(key, { ...event, key, label: before?.label ?? event.label });
    }
    return [...rows.values()];
  });
  const latest = $derived(steps.at(-1));
  const elapsed = $derived(events.at(-1)?.elapsed_ms);
  const current = $derived(events.at(-1)?.label ?? 'Enviando a pergunta…');
  const format = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 });
</script>

{#if live || events.length}
  <details class="activity-log" class:live open={Boolean(steps.length)}>
    <summary>
      {#if live}
        <span class="working" aria-hidden="true"></span>
        <span>{current}</span>
      {:else}
        <Activity size={15} aria-hidden="true" />
        <span>Atividade da consulta</span>
        {#if elapsed != null}<small>{format.format(elapsed / 1000)} s</small>{/if}
      {/if}
      <ChevronDown size={14} class="activity-chevron" aria-hidden="true" />
    </summary>
    <ol aria-label="Etapas executadas">
      {#if !events.length}<li><CircleDot size={15} aria-hidden="true" /><span>{current}</span></li>{/if}
      {#each steps as event (event.key)}
        <li>
          {#if event.status === 'error' || event.status === 'skipped'}<CircleAlert size={15} class="activity-error" aria-hidden="true" />
          {:else if event.status === 'done' || event.phase === 'tool_done' || event.phase === 'completed'}
            <Check size={15} class="activity-ok" aria-hidden="true" />
          {:else if live && event.status === 'running'}<span class="working" aria-hidden="true"></span>
          {:else}<CircleDot size={15} aria-hidden="true" />{/if}
          <div>
            <span>{event.label}</span>
            {#if event.detail && event.detail !== event.label}<span>{event.detail}</span>{/if}
            {#if event.method || event.tool || event.model}
              <small>{[event.method, event.tool, event.model].filter(Boolean).join(' · ')}</small>
            {/if}
            {#if event.parameters && Object.keys(event.parameters).length}
              <code>{JSON.stringify(event.parameters)}</code>
            {/if}
          </div>
        </li>
      {/each}
    </ol>
  </details>
  {#if live}<p class="sr-only" role="status">{current}{latest ? ' · ' + latest.detail : ''}</p>{/if}
{/if}

<style>
  .activity-log { min-width: 0; color: var(--muted); font-size: .8rem; }
  summary { display: inline-flex; align-items: center; gap: 7px; max-width: 100%; min-height: 28px; cursor: pointer; overflow-wrap: anywhere; }
  summary::-webkit-details-marker { display: none; }
  summary:hover, .live summary { color: var(--text); }
  summary small { white-space: nowrap; }
  summary :global(svg), .working { flex: none; }
  summary :global(.activity-chevron) { color: var(--muted); }
  details[open] summary :global(.activity-chevron) { transform: rotate(180deg); }
  ol { display: grid; gap: 6px; list-style: none; padding: 3px 0 4px 3px; margin: 0; max-height: 260px; overflow: auto; }
  li { display: grid; grid-template-columns: 15px minmax(0,1fr); align-items: start; gap: 7px; }
  li div { display: grid; gap: 2px; }
  li code { overflow-wrap: anywhere; white-space: pre-wrap; }
  :global(.activity-ok) { color: var(--accent); }
  :global(.activity-error) { color: var(--critical); }
  .working { width: 12px; height: 12px; border: 2px solid var(--border-strong); border-top-color: var(--accent); border-radius: 50%; animation: spin .9s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .working { animation: none; } }
</style>
