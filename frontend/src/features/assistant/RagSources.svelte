<script>
  import { BookOpen, ExternalLink } from '@lucide/svelte';

  let { sources = [] } = $props();
</script>

{#if sources.length}
  <details class="rag-sources">
    <summary><BookOpen size={16} aria-hidden="true" /> Fontes do acervo ({sources.length})</summary>
    <ol>
      {#each sources as source, index (source.id)}
        <li>
          <h3>[{index + 1}] {source.title}</h3>
          <p>{source.text}</p>
          {#if source.url?.startsWith('/api/activity?')}
            <a href={source.url} target="_blank" rel="noreferrer">Ver dados de origem <ExternalLink size={13} aria-hidden="true" /></a>
          {/if}
        </li>
      {/each}
    </ol>
  </details>
{/if}

<style>
  .rag-sources { min-width: 0; }
  summary { display: flex; align-items: center; gap: 7px; cursor: pointer; font-size: .8rem; color: var(--muted); }
  summary :global(svg), a { color: var(--accent); }
  ol { display: grid; gap: 10px; padding: 0; margin: 12px 0 3px; list-style: none; }
  li + li { padding-top: 10px; border-top: 1px solid var(--border); }
  h3 { margin: 0; font-size: 1rem; }
  p { margin: 5px 0; font-size: .82rem; color: var(--muted); line-height: 1.5; }
  a { display: inline-flex; align-items: center; gap: 4px; font-size: .78rem; text-decoration: underline; }
</style>
