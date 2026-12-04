<script>
  import { onDestroy, onMount, tick } from 'svelte';
  import { ArrowUp, Brain, ChevronDown, History, MessageSquare, Pencil, Pin, Plus, Sparkles, Square, Trash2, X } from '@lucide/svelte';
  import OperationNarration from '../features/assistant/OperationNarration.svelte';
  import ActivityLog from '../features/assistant/ActivityLog.svelte';
  import AssistantResult from '../features/assistant/AssistantResult.svelte';
  import RagSources from '../features/assistant/RagSources.svelte';
  import {
    conversationPrefix, loadConversations, loadSettings, newConversation, removeConversation,
    requestAssistant, saveConversation, saveSettings,
  } from '../features/assistant/conversations.js';

  let conversations = $state([]);
  let activeId = $state(null);
  let thinking = $state(false);
  let mode = $state('auto');
  let prompt = $state('');
  let pending = $state(null);
  let errors = $state({});
  let storageError = $state('');
  let historyOpen = $state(false);
  let scroller;
  let input;
  let controller;
  let deleteDialog;
  let cancelDelete;
  let deletion = $state(null);
  let deleteError = $state('');
  let editingTitle = $state(false);
  let titleDraft = $state('');

  const active = $derived(conversations.find(item => item.id === activeId));
  const sorted = $derived(conversations.toSorted((a, b) => b.updated - a.updated));
  const groups = $derived([
    { name: 'Fixadas', items: sorted.filter(item => item.pinned) },
    { name: 'Recentes', items: sorted.filter(item => !item.pinned) },
  ]);

  onMount(() => {
    try {
      conversations = loadConversations();
      const settings = loadSettings();
      activeId = conversations.some(item => item.id === settings.active) ? settings.active : null;
      thinking = settings.think === true;
      mode = settings.mode === 'chat' ? 'chat' : 'auto';
      if (activeId) void scrollToEnd();
    } catch {
      storageError = 'Não foi possível acessar as conversas salvas neste navegador.';
    }
  });
  onDestroy(() => controller?.abort());

  function syncConversations(event) {
    if (event.storageArea !== localStorage || (event.key && !event.key.startsWith(conversationPrefix))) return;
    try {
      conversations = loadConversations();
      if (!conversations.some(item => item.id === activeId)) activeId = null;
    } catch {
      storageError = 'Não foi possível atualizar as conversas salvas neste navegador.';
    }
  }

  function storeSettings() {
    try {
      saveSettings(activeId, thinking, mode);
    } catch {
      storageError = 'O navegador não conseguiu salvar as preferências do assistente.';
    }
  }

  function updateConversation(conversation) {
    conversations = [...conversations.filter(item => item.id !== conversation.id), conversation];
    try {
      saveConversation(conversation);
    } catch {
      storageError = 'O navegador não conseguiu salvar esta conversa.';
    }
  }

  async function scrollToEnd() {
    await tick();
    if (scroller) scroller.scrollTop = scroller.scrollHeight;
  }

  function openConversation(id) {
    activeId = id;
    historyOpen = false;
    editingTitle = false;
    prompt = '';
    storeSettings();
    void scrollToEnd();
  }

  function startConversation() {
    openConversation(null);
    input?.focus();
  }

  function togglePin(item) {
    updateConversation({ ...item, pinned: !item.pinned });
  }

  function editTitle() {
    titleDraft = active.title;
    editingTitle = true;
  }

  function renameConversation(event) {
    event.preventDefault();
    const title = titleDraft.trim();
    if (title && active) updateConversation({ ...active, title });
    editingTitle = false;
  }

  async function requestDelete() {
    if (!active || pending?.id === activeId) return;
    deletion = { id: active.id, title: active.title };
    deleteError = '';
    await tick();
    deleteDialog.showModal();
    cancelDelete?.focus();
  }

  function deleteConversation() {
    if (!deletion || pending?.id === deletion.id) return;
    const id = deletion.id;
    try {
      removeConversation(id);
    } catch {
      deleteError = 'Não foi possível excluir a cópia salva no navegador.';
      return;
    }
    conversations = conversations.filter(item => item.id !== id);
    deleteDialog.close();
    if (activeId === id) startConversation();
  }

  function toggleThinking() {
    thinking = !thinking;
    storeSettings();
  }

  function toggleMode() {
    mode = mode === 'chat' ? 'auto' : 'chat';
    storeSettings();
  }

  async function send(question = prompt) {
    const content = question.trim();
    if (!content || pending) return;
    const conversation = active ?? newConversation(content);
    const id = conversation.id;
    const last = conversation.messages.at(-1);
    const messages = last?.role === 'user' && last.content === content
      ? conversation.messages
      : [...conversation.messages, { id: crypto.randomUUID(), role: 'user', content }];
    const think = thinking;
    activeId = id;
    prompt = '';
    errors = { ...errors, [id]: '' };
    pending = { id, events: [], text: '' };
    controller = new AbortController();
    updateConversation({ ...conversation, messages, updated: Date.now() });
    storeSettings();
    void scrollToEnd();

    try {
      const result = await requestAssistant(messages, {
        think, mode, signal: controller.signal,
        onActivity: event => {
          pending.events.push(event);
          if (activeId === id) void scrollToEnd();
        },
        onText: text => {
          pending.text += text;
          if (activeId === id) void scrollToEnd();
        },
      });
      const current = conversations.find(item => item.id === id);
      if (current) updateConversation({
        ...current,
        messages: [...current.messages, { id: crypto.randomUUID(), role: 'assistant', content: result.message, result }],
        updated: Date.now(),
      });
    } catch (error) {
      errors = {
        ...errors,
        [id]: {
          message: error.name === 'AbortError' ? 'Consulta cancelada.' : error.message,
          events: [...(pending?.events ?? [])], retry: content,
        },
      };
      if (activeId === id && !prompt) prompt = content;
    } finally {
      pending = null;
      controller = undefined;
      if (activeId === id) void scrollToEnd();
    }
  }

  function submit(event) {
    event.preventDefault();
    void send();
  }

  function handleComposerKey(event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      void send();
    }
  }
</script>

<svelte:window onstorage={syncConversations} />

<svelte:head><title>Assistente · PrevIA</title></svelte:head>

<div class="assistant-page">
  <div class="workspace" class:history-open={historyOpen}>
    <aside class="history-panel" class:open={historyOpen} id="assistant-history" aria-label="Histórico de conversas">
      <div class="history-top">
        <h2>Conversas</h2>
        <button class="icon-button" type="button" title="Nova conversa" aria-label="Nova conversa" onclick={startConversation}>
          <Plus size={18} aria-hidden="true" />
        </button>
      </div>
      <div class="history-items">
        {#if !conversations.length}
          <p class="muted">Suas conversas aparecem aqui.</p>
        {/if}
        {#each groups as group (group.name)}
          {#if group.items.length}
            <h3>{group.name}</h3>
            <ul>
              {#each group.items as item (item.id)}
                <li class:selected={activeId === item.id}>
                  <button class="thread-button" type="button" aria-current={activeId === item.id ? 'true' : undefined}
                    title={item.title} onclick={() => openConversation(item.id)}>
                    <MessageSquare size={15} aria-hidden="true" /><span>{item.title}</span>
                  </button>
                  <button class="icon-button" type="button" aria-pressed={item.pinned}
                    title={item.pinned ? 'Desafixar conversa' : 'Fixar conversa'}
                    aria-label={(item.pinned ? 'Desafixar ' : 'Fixar ') + item.title} onclick={() => togglePin(item)}>
                    <Pin size={15} aria-hidden="true" />
                  </button>
                </li>
              {/each}
            </ul>
          {/if}
        {/each}
      </div>
      <p class="storage-note">Salvas neste navegador</p>
    </aside>

    <section class="chat" aria-label="Conversa com o assistente">
      <div class="chat-heading">
        <button class="button button-outline history-toggle" type="button" aria-expanded={historyOpen}
      aria-controls="assistant-history" onclick={() => { historyOpen = !historyOpen; }}>
      <History size={17} aria-hidden="true" /> Conversas <ChevronDown size={15} aria-hidden="true" />
    </button>
        <div class="chat-title">
          <span>Assistente PrevIA</span>
        {#if editingTitle && active}
          <form class="rename" onsubmit={renameConversation}>
            <input aria-label="Título da conversa" maxlength="72" bind:value={titleDraft} />
            <button class="button button-outline" type="submit">Salvar</button>
            <button class="icon-button" type="button" aria-label="Cancelar edição" onclick={() => { editingTitle = false; }}><X size={17} aria-hidden="true" /></button>
          </form>
        {:else}
          <h2>{active?.title ?? 'Nova conversa'}</h2>
          {#if active}
            <div class="chat-actions">
              <button class="icon-button" type="button" aria-label="Renomear conversa" title="Renomear conversa" onclick={editTitle}>
                <Pencil size={16} aria-hidden="true" />
              </button>
              <button class="icon-button" type="button" aria-label="Excluir conversa" title="Excluir conversa" disabled={pending?.id === activeId} onclick={requestDelete}>
                <Trash2 size={16} aria-hidden="true" />
              </button>
            </div>
          {/if}
        {/if}
        </div>
      </div>

      <div class="transcript" bind:this={scroller}>
        {#if active}
          <ol class="messages" aria-label="Mensagens da conversa">
            {#each active.messages as message (message.id)}
              <li class:user={message.role === 'user'} class:answer={message.role === 'assistant'}>
                {#if message.role === 'assistant'}
                  <div class="answer-label"><Sparkles size={17} aria-hidden="true" /><strong>PrevIA</strong>
                    {#if message.result?.model}<small>{message.result.model}{message.result.thinking ? ' · modo pensar' : ''}</small>{/if}
                  </div>
                {/if}
                {#if message.result}
                  <OperationNarration events={message.result.events} />
                {/if}
                {#if message.content}<p>{message.content}</p>{/if}
                {#if message.result}
                  <AssistantResult result={message.result} />
                  <RagSources sources={message.result.sources} />
                  <ActivityLog events={message.result.events} />
                {/if}
              </li>
            {/each}
          </ol>
        {:else}
          <div class="empty-chat">
            <Sparkles size={32} aria-hidden="true" />
            <h2>O que você quer explorar?</h2>
          </div>
        {/if}

        {#if pending && pending.id === activeId}
          <div class="latest-activity">
            <OperationNarration events={pending.events} live />
            <ActivityLog events={pending.events} live />
            {#if pending.text}<p class="draft-reply">{pending.text}</p>{/if}
          </div>
        {/if}
        {#if errors[activeId]}
          {@const failure = errors[activeId]}
          <p class="notice" role="alert">{failure.message}</p>
          <OperationNarration events={failure.events} />
          <ActivityLog events={failure.events} />
          <button class="button button-outline retry" type="button" disabled={Boolean(pending)}
            onclick={() => send(failure.retry)}>Tentar novamente</button>
        {/if}
      </div>

      <div class="composer-wrap">
        {#if storageError}<p class="notice" role="alert">{storageError}</p>{/if}
        <form class="composer" onsubmit={submit}>
          <label class="sr-only" for="assistant-question">Mensagem para o assistente</label>
          <textarea id="assistant-question" bind:this={input} bind:value={prompt} rows="2" maxlength="1600"
            placeholder={mode === 'chat' ? 'Digite sua mensagem…' : 'Pergunte ou converse…'} onkeydown={handleComposerKey}></textarea>
          <div class="composer-actions">
            <div class="composer-options">
              <button type="button" class="think" aria-pressed={thinking} onclick={toggleThinking}>
                <Brain size={17} aria-hidden="true" /> Pensar
              </button>
              <button type="button" class="think" aria-pressed={mode === 'chat'} onclick={toggleMode}>
                <MessageSquare size={17} aria-hidden="true" /> Só bate-papo
              </button>
            </div>
            {#if pending?.id === activeId && pending}
              <button type="button" class="send" title="Cancelar consulta" aria-label="Cancelar consulta" onclick={() => controller?.abort()}>
                <Square size={15} aria-hidden="true" />
              </button>
            {:else}
              <button type="submit" class="send" title="Enviar mensagem" aria-label="Enviar mensagem" disabled={!prompt.trim() || Boolean(pending)}>
                <ArrowUp size={19} aria-hidden="true" />
              </button>
            {/if}
          </div>
        </form>
        <p class="composer-note">{mode === 'chat' ? 'Conversa sem consultar o acervo.' : 'O acervo reúne detecções históricas por satélite.'}</p>
      </div>
    </section>
  </div>
</div>
<dialog class="delete-dialog" bind:this={deleteDialog} aria-labelledby="delete-conversation-title"
  aria-describedby="delete-conversation-description" onclose={() => { deletion = null; }}>
  <h2 id="delete-conversation-title">Excluir conversa?</h2>
  <p id="delete-conversation-description">A conversa <strong>{deletion?.title}</strong> será removida do histórico deste navegador.</p>
  {#if deleteError}<p class="notice" role="alert">{deleteError}</p>{/if}
  <div class="delete-actions">
    <button class="button button-outline" type="button" bind:this={cancelDelete} onclick={() => deleteDialog.close()}>Cancelar</button>
    <button class="button destructive" type="button" onclick={deleteConversation}>Excluir conversa</button>
  </div>
</dialog>

<style>
  .assistant-page { display: grid; grid-template-rows: minmax(0, 1fr); height: 100%; min-height: 0; padding: clamp(6px, 1vw, 16px); }
  .history-top, .chat-heading, .composer-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
  .history-toggle { display: none; }
  .workspace { display: grid; grid-template-columns: clamp(200px, 22vw, 296px) minmax(0, 1fr); gap: 12px; min-height: 0; }
  .history-panel, .chat { min-height: 0; min-width: 0; border: 1px solid var(--border); border-radius: 24px; background: var(--surface); }
  .history-panel { display: grid; grid-template-rows: auto minmax(0, 1fr) auto; padding: 12px; }
  .history-top h2, .chat-heading h2 { font-size: 1.35rem; }
  .history-items { min-height: 0; overflow: auto; padding-block: 8px; }
  .history-items h3 { margin: 12px 7px 5px; font-family: var(--body); font-size: .7rem; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
  .history-items ul { display: grid; gap: 3px; list-style: none; margin: 0; padding: 0; }
  .history-items li { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; border: 1px solid transparent; border-radius: var(--control-radius); }
  .history-items li.selected { background: var(--accent-surface); border-color: var(--accent-border); }
  .thread-button { display: flex; align-items: center; gap: 7px; min-height: 40px; min-width: 0; padding: 4px 6px; color: var(--text); text-align: left; font-size: .82rem; }
  .thread-button span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .thread-button :global(svg) { flex: none; }
  .icon-button, .thread-button, .think, .send { border: 0; background: none; color: inherit; cursor: pointer; }
  .icon-button { display: grid; place-items: center; flex: none; width: 36px; height: 36px; border-radius: var(--control-radius); color: var(--muted); }
  .icon-button:hover:enabled, .thread-button:hover { color: var(--accent); background: var(--background); }
  .icon-button[aria-pressed='true'] { color: var(--accent); }
  .icon-button:disabled { opacity: .55; cursor: default; }
  .storage-note, .muted { color: var(--muted); font-size: .77rem; }
  .storage-note { margin: 0; padding: 11px 4px 0; border-top: 1px solid var(--border); }
  .muted { margin: 6px; }
  .chat { display: grid; grid-template-rows: auto minmax(0, 1fr) auto; background: var(--background); overflow: hidden; }
  .chat-heading { min-height: 55px; padding: 8px 14px; border-bottom: 1px solid var(--border); background: var(--surface); }
  .chat-title { display: flex; align-items: center; justify-content: space-between; flex: 1; min-width: 0; flex-wrap: wrap; column-gap: 12px; }
  .chat-title > span { color: var(--muted); font-size: .74rem; }
  .chat-heading h2 { flex: 1; font-size: 1rem; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .chat-actions { display: flex; }
  .rename { display: flex; width: 100%; min-width: 0; align-items: center; gap: 6px; }
  .rename input { min-width: 0; flex: 1; padding: 8px; color: var(--text); border-radius: var(--control-radius); border: 1px solid var(--border-strong); background: var(--background); }
  .rename .button { min-height: 34px; padding: 4px 9px; }
  .transcript { min-height: 0; overflow: auto; padding: clamp(12px, 2vw, 24px); scrollbar-gutter: stable; }
  .empty-chat { display: grid; place-content: center; justify-items: center; gap: 13px; min-height: 100%; text-align: center; }
  .empty-chat > :global(svg) { color: var(--accent); }
  .empty-chat h2 { font-size: clamp(1.65rem, 4vw, 2.3rem); }
  .think { display: inline-flex; align-items: center; justify-content: center; gap: 7px; min-height: 40px; padding: 7px 10px; border-radius: var(--control-radius); border: 1px solid var(--border); font-size: .81rem; }
  .think[aria-pressed='true'] { background: var(--accent-surface); border-color: var(--accent); }
  .think[aria-pressed='true'] :global(svg) { color: var(--accent); }
  .messages { display: grid; gap: 18px; max-width: 1200px; margin: 0 auto; padding: 0; list-style: none; }
  .messages li { min-width: 0; }
  .messages p { margin: 0; line-height: 1.55; overflow-wrap: anywhere; white-space: pre-wrap; }
  .user { justify-self: end; max-width: min(88%, 600px); padding: 9px 13px; background: var(--accent-surface); border: 1px solid var(--accent-border); border-radius: 21px 21px 7px 21px; }
  .answer { display: grid; gap: 9px; }
  .answer-label { display: flex; flex-wrap: wrap; align-items: center; gap: 9px; }
  .answer-label :global(svg) { color: var(--accent); }
  .answer-label small { color: var(--muted); font-size: .83rem; }
  .latest-activity { max-width: 1200px; margin: 16px auto 0; }
  .draft-reply { margin: 8px 0 0; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; }
  .retry { margin-top: 6px; }
  .composer-options { display: flex; flex-wrap: wrap; gap: 6px; }
  .notice { margin: 8px 0; padding: 8px; border: 1px solid var(--critical); border-radius: var(--control-radius); color: var(--text); font-size: .85rem; }
  .composer-wrap { width: min(100%, 1240px); justify-self: center; padding: 8px 12px 10px; }
  .composer { display: grid; gap: 4px; padding: 8px; border: 1px solid var(--border-strong); border-radius: 24px; background: var(--surface); }
  .composer:focus-within { border-color: var(--accent); }
  textarea { width: 100%; padding: 6px; min-height: 48px; max-height: 150px; resize: vertical; border: 0; background: transparent; color: var(--text); font: inherit; }
  textarea:focus { outline: none; }
  textarea::placeholder { color: var(--muted); }
  .send { display: grid; place-items: center; width: 40px; height: 40px; border-radius: var(--control-radius); background: var(--accent); color: var(--on-accent); }
  .send:hover:enabled { background: var(--accent-hover); }
  .send:disabled { opacity: .45; cursor: default; }
  .composer-note { margin: 6px 0 0; color: var(--muted); font-size: .72rem; text-align: center; }
  .delete-dialog { width: min(430px, calc(100% - 28px)); padding: 18px; border: 1px solid var(--border-strong); border-radius: 24px; background: var(--surface); color: var(--text); }
  .delete-dialog::backdrop { background: #0e1715b3; }
  .delete-dialog h2 { font-size: 1.5rem; }
  .delete-dialog p { margin: 8px 0 0; overflow-wrap: anywhere; color: var(--muted); }
  .delete-actions { display: flex; justify-content: end; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
  .destructive { background: var(--critical); color: var(--on-accent); }
  .destructive:hover { background: color-mix(in srgb, var(--critical), var(--text) 12%); }
  @media (max-width: 760px) {
    .assistant-page { padding: 6px; }
    .history-toggle { display: inline-flex; }
    .workspace { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); gap: 6px; }
    .workspace.history-open { grid-template-rows: auto minmax(0, 1fr); }
    .chat-title { align-items: flex-start; flex-direction: column; }
    .chat-title h2 { width: 100%; }
    .chat, .history-panel { border-radius: 18px; }
    .history-panel { display: none; max-height: 220px; }
    .history-panel.open { display: grid; }
    .history-open .chat { grid-row: 2; }
  }
</style>
