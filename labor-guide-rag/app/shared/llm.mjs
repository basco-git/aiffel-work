/** OpenAI-compatible client: model check, SSE streaming, error classification. */
export class LlmError extends Error {
  constructor(kind, message, extra = {}) {
    super(message);
    this.name = 'LlmError';
    this.kind = kind; // connection|auth|not_found|rate_limit|server|bad_request|timeout|aborted|truncated|stream_error|config
    Object.assign(this, extra);
  }
}

export function normalizeBaseUrl(value) {
  let url;
  try { url = new URL(String(value).trim()); } catch { throw new LlmError('config', 'API 주소 형식이 올바르지 않습니다. /v1까지 포함한 전체 주소를 입력하세요.'); }
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (url.protocol !== 'https:' && !(url.protocol === 'http:' && local)) {
    throw new LlmError('config', '원격 API 주소는 https://여야 합니다. http는 로컬(localhost) 서버만 허용합니다.');
  }
  return url.href.replace(/\/+$/, '');
}

/**
 * The ngrok header skips ngrok's browser warning page, but other APIs (e.g. Gemini) reject it in the CORS
 * preflight (403), so it is only sent to ngrok hosts.
 */
export function requestHeaders(key, base = '') {
  const h = { 'Content-Type': 'application/json' };
  if (/\.ngrok(-free)?\.(app|dev|io)$/.test(hostOf(base))) h['ngrok-skip-browser-warning'] = '1';
  if (key) h.Authorization = `Bearer ${key}`;
  return h;
}

function hostOf(base) { try { return new URL(base).hostname; } catch { return ''; } }

export function httpError(status, retryAfter, detail = '') {
  const tail = detail ? ` (서버 응답: ${detail.slice(0, 160)})` : '';
  if (status === 401 || status === 403) return new LlmError('auth', `인증 오류 ${status}: API 키를 확인하세요.${tail}`, { status });
  if (status === 404) return new LlmError('not_found', `404: 주소의 /v1 경로 또는 모델명을 확인하세요.${tail}`, { status });
  if (status === 429) return new LlmError('rate_limit', `429: 요청이 너무 많습니다. ${retryAfter ? `${retryAfter}초 뒤` : '잠시 후'} 다시 시도하세요.${tail}`, { status, retryAfter });
  if (status >= 500) return new LlmError('server', `서버 오류 ${status}: 잠시 후 다시 시도하세요.${tail}`, { status });
  if (status === 400) return new LlmError('bad_request', `400: 서버가 요청 옵션을 거부했습니다.${tail}`, { status });
  return new LlmError('server', `HTTP ${status}${tail}`, { status });
}

/** External abort + one restartable watchdog timer. Always call clear(). */
function combine(signal, timeoutMs) {
  const own = new AbortController();
  let timer = null;
  const arm = (ms, message) => {
    if (timer) clearTimeout(timer);
    timer = ms ? setTimeout(() => own.abort(new LlmError('timeout', message)), ms) : null;
  };
  arm(timeoutMs, '응답 없음: 서버가 제한 시간 안에 응답하지 않았습니다. 모델이 생각 중일 수 있으니 잠시 후 다시 시도하세요.');
  const merged = signal ? AbortSignal.any([signal, own.signal]) : own.signal;
  return {
    signal: merged,
    clear: () => { if (timer) clearTimeout(timer); timer = null; },
    idle: (ms) => () => arm(ms, '응답 없음: 스트림이 중간에 멈췄습니다.'),
  };
}

async function send(url, init, fetchImpl, signal) {
  try {
    return await fetchImpl(url, { ...init, signal });
  } catch (error) {
    if (signal?.aborted) throw signal.reason instanceof LlmError ? signal.reason : new LlmError('aborted', '사용자가 중지했습니다.');
    throw new LlmError('connection', 'API 서버에 연결하지 못했습니다. 주소·서버 실행 여부를 확인하세요. curl은 되는데 브라우저만 실패하면 CORS·ngrok 안내 페이지 문제일 수 있습니다.', { cause: error });
  }
}

async function readError(response) {
  try { return (await response.text()).replace(/\s+/g, ' ').trim(); } catch { return ''; }
}

/** @param {{baseUrl: string, key?: string, signal?: AbortSignal, fetchImpl?: typeof fetch, timeoutMs?: number}} options */
export async function listModels({ baseUrl, key, signal, fetchImpl = fetch, timeoutMs = 20000 }) {
  const base = normalizeBaseUrl(baseUrl);
  const c = combine(signal, timeoutMs);
  try {
    const response = await send(`${base}/models`, { headers: requestHeaders(key, base) }, fetchImpl, c.signal);
    if (!response.ok) throw httpError(response.status, response.headers.get('retry-after'), await readError(response));
    const type = response.headers.get('content-type') ?? '';
    if (!type.includes('json')) throw new LlmError('connection', 'JSON 대신 다른 형식(HTML 등)이 왔습니다. ngrok 안내 페이지이거나 주소가 틀렸을 수 있습니다.');
    const body = await response.json();
    // Gemini's OpenAI-compatible list returns "models/<id>" while chat accepts "<id>".
    return (body.data ?? []).map((m) => m.id).filter((id) => typeof id === 'string').map((id) => id.replace(/^models\//, ''));
  } finally { c.clear(); }
}

/**
 * Stream /chat/completions. onDelta receives content text only; reasoning text
 * (vLLM reasoning parser) goes to onReasoning and is never shown as the answer.
 * @typedef {{baseUrl: string, key?: string, model: string, messages: any[], extraBody?: Record<string, any>,
 *   signal?: AbortSignal, onDelta?: (delta: string, full: string) => void, onReasoning?: (text: string) => void,
 *   fetchImpl?: typeof fetch, firstByteTimeoutMs?: number, idleTimeoutMs?: number}} StreamOptions
 * @param {StreamOptions} options
 * @returns {Promise<{text: string, finishReason: string | null}>}
 */
export async function streamChat({ baseUrl, key, model, messages, extraBody = {}, signal,
  onDelta = () => {}, onReasoning = () => {}, fetchImpl = fetch, firstByteTimeoutMs = 180000, idleTimeoutMs = 120000 }) {
  const base = normalizeBaseUrl(baseUrl);
  if (!model) throw new LlmError('config', '모델명을 입력하세요.');
  const c = combine(signal, firstByteTimeoutMs);
  let text = '';
  let finishReason = null;
  let done = false;
  try {
    const response = await send(`${base}/chat/completions`, {
      method: 'POST', headers: requestHeaders(key, base),
      body: JSON.stringify({ model, messages, stream: true, ...extraBody }),
    }, fetchImpl, c.signal);
    if (!response.ok) throw httpError(response.status, response.headers.get('retry-after'), await readError(response));
    if (!response.body) throw new LlmError('stream_error', '스트림 본문이 없습니다.');
    const bump = c.idle(idleTimeoutMs);
    bump();
    const reader = response.body.getReader();
    // A stalled body may ignore the fetch signal; cancelling the reader unblocks read().
    const onAbort = () => reader.cancel().catch(() => {});
    c.signal.addEventListener('abort', onAbort, { once: true });
    const decoder = new TextDecoder();
    let buffer = '';
    const handle = (line) => {
      if (!line.startsWith('data:')) return;
      const payload = line.slice(5).trim();
      if (!payload) return;
      if (payload === '[DONE]') { done = true; return; }
      let frame;
      try { frame = JSON.parse(payload); } catch { throw new LlmError('stream_error', '스트림 조각을 해석하지 못했습니다.'); }
      if (frame.error) throw new LlmError('stream_error', `서버 스트림 오류: ${frame.error.message ?? JSON.stringify(frame.error)}`);
      const choice = frame.choices?.[0];
      const delta = choice?.delta ?? {};
      const reasoning = delta.reasoning ?? delta.reasoning_content;
      if (typeof reasoning === 'string' && reasoning) onReasoning(reasoning);
      if (typeof delta.content === 'string' && delta.content) { text += delta.content; onDelta(delta.content, text); }
      if (choice?.finish_reason) finishReason = choice.finish_reason;
    };
    try {
      while (!done) {
        let chunk;
        try { chunk = await reader.read(); } catch (error) {
          if (c.signal.aborted) throw c.signal.reason instanceof LlmError ? c.signal.reason : new LlmError('aborted', '사용자가 중지했습니다.');
          throw new LlmError('truncated', '응답이 중단되었습니다(연결 끊김).', { cause: error });
        }
        if (chunk.done) break;
        bump();
        buffer += decoder.decode(chunk.value, { stream: true });
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() ?? '';
        for (const line of lines) { handle(line); if (done) break; }
      }
      if (!done && buffer) handle(buffer);
    } finally {
      c.signal.removeEventListener('abort', onAbort);
      reader.cancel().catch(() => {});
    }
    if (!done && c.signal.aborted) {
      throw c.signal.reason instanceof LlmError ? c.signal.reason : new LlmError('aborted', '사용자가 중지했습니다.');
    }
    if (!done) throw new LlmError('truncated', '응답이 중단되었습니다: 서버가 종료 신호([DONE]) 없이 스트림을 닫았습니다.');
    return { text, finishReason };
  } catch (error) {
    if (error instanceof LlmError) { error.partialText = text; throw error; }
    if (c.signal.aborted) {
      const reason = c.signal.reason instanceof LlmError ? c.signal.reason : new LlmError('aborted', '사용자가 중지했습니다.');
      reason.partialText = text; throw reason;
    }
    throw Object.assign(new LlmError('stream_error', String(error?.message ?? error)), { partialText: text });
  } finally { c.clear(); }
}

/**
 * Retry once without optional server-specific options when the server rejects them (400).
 * @param {StreamOptions} options
 * @returns {Promise<{text: string, finishReason: string | null, omittedOptions: string[]}>}
 */
export async function streamWithFallback(options) {
  try {
    return { ...(await streamChat(options)), omittedOptions: [] };
  } catch (error) {
    if (error.kind !== 'bad_request' || !Object.keys(options.extraBody ?? {}).length || error.partialText) throw error;
    // Vendor-specific keys (e.g. vLLM/Qwen chat_template_kwargs) go first; keep standard sampling if possible.
    const { chat_template_kwargs: vendor, ...standard } = options.extraBody;
    if (vendor !== undefined && Object.keys(standard).length) {
      try {
        return { ...(await streamChat({ ...options, extraBody: standard })), omittedOptions: ['chat_template_kwargs'] };
      } catch (e2) {
        if (e2.kind !== 'bad_request' || e2.partialText) throw e2;
      }
    }
    const omitted = Object.keys(options.extraBody);
    return { ...(await streamChat({ ...options, extraBody: {} })), omittedOptions: omitted };
  }
}
