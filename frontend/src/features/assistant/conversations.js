export const conversationPrefix = 'previa:assistant:conversation:';
export const settingsKey = 'previa:assistant:settings';

export function loadConversations() {
  const conversations = [];
  for (let index = 0; index < localStorage.length; index++) {
    const key = localStorage.key(index);
    if (!key?.startsWith(conversationPrefix)) continue;
    try {
      const item = JSON.parse(localStorage.getItem(key));
      if (item?.id === key.slice(conversationPrefix.length) && typeof item.title === 'string' && Array.isArray(item.messages)) {
        conversations.push(item);
      }
    } catch {
      // Ignore malformed records independently.
    }
  }
  return conversations;
}

export function saveConversation(conversation) {
  localStorage.setItem(conversationPrefix + conversation.id, JSON.stringify(conversation));
}

export function removeConversation(id) {
  localStorage.removeItem(conversationPrefix + id);
}

export function loadSettings() {
  return JSON.parse(localStorage.getItem(settingsKey)) ?? {};
}

export function saveSettings(active, think, mode) {
  localStorage.setItem(settingsKey, JSON.stringify({ active, think, mode }));
}

export function newConversation(question) {
  const title = question.length > 72 ? question.slice(0, 69).trimEnd() + '…' : question;
  return { id: crypto.randomUUID(), title, pinned: false, updated: Date.now(), messages: [] };
}

const operations = {
  consultar_deteccoes: ['detections', 'limit', 'offset'],
  pontos_maior_frp: ['hotspots', 'limit', 'offset'],
  resumir_deteccoes: ['summary', 'group_by'],
  consultar_serie: ['series', 'period', 'limit', 'offset'],
  consultar_frp: ['power'],
};
const scopeKeys = ['country', 'state', 'region', 'sensor', 'start_date', 'end_date', 'bbox', 'daynight', 'min_frp_mw'];

function lastQueryContext(messages) {
  const result = messages.findLast(message => message.result?.queries.length || message.result?.sources?.length)?.result;
  if (!result) return undefined;
  if (Object.hasOwn(result, 'context')) return result.context ?? undefined;
  if (!result.queries.length && result.sources?.length === 1) {
    const { country, sensor, start_date, end_date } = result.sources[0];
    return { parameters: { operation: 'summary', country, sensor, start_date, end_date } };
  }
  const queries = result.queries;
  if (queries.length !== 1) return undefined;
  const query = queries[0];
  const specification = operations[query.tool];
  if (!specification) return undefined;
  const [operation, ...keys] = specification;
  const values = { ...(query.arguments.recorte ?? query.arguments), ...query.data.filters };
  if (query.data.pagination) {
    values.limit = query.data.pagination.limit;
    values.offset = query.data.pagination.offset;
  }
  const parameters = { operation };
  for (const key of [...scopeKeys, ...keys]) {
    if (values[key] != null && values[key] !== '') parameters[key] = values[key];
  }
  return { parameters, has_more: query.data.pagination?.has_more };
}

async function readAssistantStream(body, onActivity, onText) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split('\n');
      buffer = lines.pop();
      if (done && buffer.trim()) lines.push(buffer);
      for (const line of lines) {
        if (!line.trim()) continue;
        const message = JSON.parse(line);
        if (message.type === 'activity') onActivity(message.event);
        if (message.type === 'delta') onText(message.text);
        if (message.type === 'result') return message.result;
        if (message.type === 'error') throw new Error(message.error?.message ?? 'A consulta falhou.');
      }
      if (done) break;
    }
    throw new Error('A conexão terminou antes da resposta do assistente.');
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function requestAssistant(messages, { think, mode, signal, onActivity, onText }) {
  const history = messages.slice(-10).map(({ role, content, result }) => {
    if (role === 'assistant' && result?.queries.length) {
      content += ' Consultas executadas: ' + JSON.stringify(result.queries.map(({ tool, arguments: filters }) => ({ tool, filters })));
    }
    if (role === 'assistant' && result?.sources?.length) {
      content += ' Fontes do acervo: ' + result.sources.map(source => source.title).join(' | ');
    }
    return { role, content: content.slice(0, 1600) };
  }).filter(message => message.content.trim());
  const response = await fetch('/api/assistant', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/x-ndjson' },
    body: JSON.stringify({ messages: history, think, mode, context: mode === 'auto' ? lastQueryContext(messages) : undefined }),
    signal,
  });
  if (response.ok && response.body && response.headers.get('content-type')?.includes('application/x-ndjson')) {
    return await readAssistantStream(response.body, onActivity, onText);
  }
  const payload = await response.json().catch(() => null);
  if (!response.ok || !payload) {
    throw new Error(payload?.error?.message ?? 'Falha ao consultar o assistente local.');
  }
  return payload;
}
