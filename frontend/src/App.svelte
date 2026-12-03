<script>
  import { onMount, tick } from 'svelte';
  import Skeleton from './components/Skeleton.svelte';
  import SiteLayout from './layouts/SiteLayout.svelte';
  import Landing from './pages/Landing.svelte';
  import Dashboard from './pages/Dashboard.svelte';
  import FireActivity from './pages/FireActivity.svelte';
  import Login from './pages/Login.svelte';
  import MapWorkspace from './pages/MapWorkspace.svelte';
  import RegionComparison from './pages/RegionComparison.svelte';
  import Forecast from './pages/Forecast.svelte';
  import Assistant from './pages/Assistant.svelte';

  let landingSection = $state('solucao');
  let demoSession = $state(false);
  let sessionReady = $state(false);
  let sessionBusy = $state(false);
  let sessionError = $state('');
  let loginDestination = '#/painel';
  const pageTitles = {
    '#/': 'prevIA — Monitoramento e análise de queimadas',
    '#/login': 'Login — prevIA',
    '#/painel': 'Dashboard — prevIA',
    '#/mapa': 'Mapa — prevIA',
    '#/timelapse': 'Timelapse — prevIA',
    '#/paises': 'Análise por país — prevIA',
    '#/comparativo': 'Comparar regiões — prevIA',
    '#/historico': 'Comparador histórico — prevIA',
    '#/previsor': 'Previsor — prevIA',
    '#/calendario': 'Calendário — prevIA',
    '#/assistente': 'Assistente — prevIA',
  };
  let currentPage = $state(Object.hasOwn(pageTitles, window.location.hash) ? window.location.hash : '#/');
  const checkingSession = $derived(!sessionReady && currentPage !== '#/' && currentPage !== '#/login');

  function syncRoute() {
    let hash = window.location.hash;
    if (sessionReady && Object.hasOwn(pageTitles, hash) && hash !== '#/' && hash !== '#/login' && !demoSession) {
      loginDestination = hash;
      hash = '#/login';
      window.history.replaceState(null, '', hash);
    }
    const nextPage = Object.hasOwn(pageTitles, hash) ? hash : '#/';
    const pageChanged = currentPage !== nextPage;
    if (pageChanged) {
      currentPage = nextPage;
      landingSection = 'solucao';
    }
    const sectionId = nextPage === '#/' && hash.startsWith('#') && !hash.startsWith('#/') ? hash.slice(1) : '';
    if (pageChanged || sectionId) {
      tick().then(() => {
        if (window.location.hash !== hash) return;
        const behavior = matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
        const section = sectionId ? document.getElementById(sectionId) : null;
        if (section) {
          section.scrollIntoView({ behavior, block: 'start' });
          section.focus({ preventScroll: true });
        } else if (pageChanged) {
          window.scrollTo({ top: 0, behavior });
          const main = document.getElementById('conteudo');
          main?.scrollTo({ top: 0, behavior: 'instant' });
          main?.focus({ preventScroll: true });
        }
      });
    }
    document.title = pageTitles[nextPage];
  }

  async function requestSession(method = 'GET') {
    const options = method === 'POST' ? { method, headers: { 'Content-Type': 'application/json' }, body: '{}' } : { method };
    const response = await fetch('/api/demo-session', options);
    if (!response.ok) throw new Error('Falha na sessão demonstrativa.');
    return (await response.json()).active === true;
  }

  async function enterDemo() {
    if (!sessionReady || sessionBusy) return;
    sessionBusy = true;
    sessionError = '';
    try {
      demoSession = await requestSession('POST');
      if (!demoSession) throw new Error('Sessão recusada.');
      window.location.hash = loginDestination;
      loginDestination = '#/painel';
    } catch {
      sessionError = 'Não foi possível iniciar a sessão demonstrativa. Tente novamente.';
    } finally {
      sessionBusy = false;
    }
  }

  async function leaveDemo() {
    if (!sessionReady || sessionBusy) return;
    sessionBusy = true;
    sessionError = '';
    try {
      demoSession = await requestSession('DELETE');
      if (demoSession) throw new Error('Sessão ainda ativa.');
      window.history.replaceState(null, '', '#/login');
      syncRoute();
    } catch {
      sessionError = 'Não foi possível encerrar a sessão demonstrativa. Tente novamente.';
    } finally {
      sessionBusy = false;
    }
  }

  onMount(() => {
    requestSession().then(active => { demoSession = active; }).catch(() => {}).finally(() => {
      sessionReady = true;
      syncRoute();
    });
  });
</script>

<svelte:window onhashchange={syncRoute} />
<SiteLayout {currentPage} {landingSection} onLogout={leaveDemo}>
  {#if sessionError}<p class="session-error" role="alert">{sessionError}</p>{/if}
  {#if checkingSession}
    <div class="session-placeholder">
      <p class="sr-only" role="status">Verificando sessão demonstrativa…</p>
      <Skeleton width="14rem" height="2.5rem" />
      {#if currentPage !== '#/mapa' && currentPage !== '#/timelapse'}
        <Skeleton height="clamp(14rem, 42vh, 28rem)" />
      {/if}
    </div>
  {:else if currentPage === '#/painel' && demoSession}
    <Dashboard />
  {:else if currentPage === '#/login'}
    <Login onLogin={enterDemo} busy={sessionBusy} checking={!sessionReady} />
  {:else if currentPage === '#/mapa' && demoSession}
    <MapWorkspace />
  {:else if currentPage === '#/timelapse' && demoSession}
    <MapWorkspace timelineOnly />
  {:else if currentPage === '#/paises' && demoSession}
    <Dashboard countryOnly />
  {:else if currentPage === '#/comparativo' && demoSession}
    <RegionComparison />
  {:else if currentPage === '#/historico' && demoSession}
    <RegionComparison historical />
  {:else if currentPage === '#/previsor' && demoSession}
    <Forecast />
  {:else if currentPage === '#/calendario' && demoSession}
    <FireActivity />
  {:else if currentPage === '#/assistente' && demoSession}
    <Assistant />
  {:else}
    <Landing onSectionChange={(id) => { landingSection = id; }} />
  {/if}
</SiteLayout>

<style>
  .session-error { margin: 12px; padding: 10px 14px; border: 1px solid var(--critical); border-radius: var(--control-radius); color: var(--text); background: var(--surface); }
  .session-placeholder { display: grid; gap: 16px; padding: clamp(12px, 2.5vw, 32px); }
  @media (prefers-reduced-motion: reduce) {
    :global(html) { scroll-behavior: auto; }
  }
</style>
