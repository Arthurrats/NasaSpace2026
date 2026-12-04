<script>
  let { events = [], live = false } = $props();
  const lines = $derived(events.filter(event => event.phase === 'commentary' && event.commentary));
</script>

{#if lines.length}
  <div class="comments" role={live ? 'log' : 'region'} aria-label="Comentários do PrevIA">
    {#each lines as event, index (index)}
      <p>{event.commentary}</p>
    {/each}
  </div>
{/if}

<style>
  .comments { display: grid; gap: 7px; margin-block: 6px 12px; }
  p { margin: 0; color: var(--text); line-height: 1.55; overflow-wrap: anywhere; }
</style>
