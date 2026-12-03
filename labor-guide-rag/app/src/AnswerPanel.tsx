import { Fragment, useEffect, useRef, useState } from 'react';
import type { Chunk, SearchResult } from './types';
import type { Connection } from './ConnectionPanel';
import { buildMessages, extractCitations, looksLikeRefusal, selectContext } from '../shared/prompt.mjs';
import { streamWithFallback } from '../shared/llm.mjs';
import { runJudge } from '../shared/judge.mjs';
import { detectAndCalculate, formatCalcForPrompt } from '../shared/calc.mjs';
import type { FeedbackStore } from './feedbackStore';

export const ANSWER_SAMPLING = { temperature: 0, max_tokens: 1500 } as const;
/** Which retrieved sources went into the prompt and which the answer cited (shown in the side list). */
export interface AnswerUse { contextIds: string[]; citedIds: string[] }
const SETTINGS_KINDS = new Set(['connection', 'auth', 'not_found', 'config']);

type GenStatus = 'idle' | 'generating' | 'done' | 'stopped' | 'error';
interface JudgeState { status: 'idle' | 'running' | 'done' | 'error' | 'skipped'; result?: any; raw?: any; input?: any; error?: string; omitted?: string[] }
interface ContextItem { id: string; section: string; url: string; text: string; source_type: string; method: string; score: number }

const KIND_HINT: Record<string, string> = {
  connection: '서버가 꺼져 있거나 주소가 바뀌었을 수 있습니다. Colab이 재시작되면 터널 주소가 바뀝니다.',
  auth: '인증을 켠 서버라면 키를 확인하세요.',
  not_found: '주소 끝의 /v1과 모델명을 확인하세요.',
  rate_limit: '잠시 기다린 뒤 다시 시도하세요.',
  server: '서버 측 오류입니다. 잠시 후 다시 시도하세요.',
  timeout: '모델이 오래 생각 중일 수 있습니다. 잠시 후 다시 시도하세요.',
  truncated: '응답이 끝까지 오지 않았습니다. 다시 생성하세요.',
  config: '연결 설정을 확인하세요.',
};

async function copy(value: unknown, setMsg: (m: string) => void, label: string) {
  try { await navigator.clipboard.writeText(JSON.stringify(value, null, 2)); setMsg(`${label}을(를) 복사했습니다.`); }
  catch { setMsg('클립보드 접근이 제한됐습니다.'); }
}

export default function AnswerPanel({ result, runId, connection, corpusDigest, store, onSaved, onOpenChunk, onOpenSettings, onUse }: {
  result: SearchResult; runId: number; connection: Connection; corpusDigest: string;
  store: FeedbackStore; onSaved: () => void; onOpenChunk: (c: Chunk) => void;
  onOpenSettings?: () => void; onUse?: (use: AnswerUse) => void;
}) {
  const [status, setStatus] = useState<GenStatus>('idle');
  const [text, setText] = useState('');
  const [thinking, setThinking] = useState(0);
  const [error, setError] = useState<{ kind: string; message: string } | null>(null);
  const [context, setContext] = useState<ContextItem[]>([]);
  const [omitted, setOmitted] = useState<string[]>([]);
  const [judge, setJudge] = useState<JudgeState>({ status: 'idle' });
  const [answerId, setAnswerId] = useState('');
  const [elapsed, setElapsed] = useState<number | null>(null);
  const [copyMsg, setCopyMsg] = useState('');
  const controller = useRef<AbortController | null>(null);
  const active = useRef(0);

  const configured = Boolean(connection.baseUrl.trim() && connection.model.trim());
  const calc = detectAndCalculate(result.query);

  const generate = async () => {
    controller.current?.abort();
    const ticket = ++active.current;
    const ctrl = new AbortController();
    controller.current = ctrl;
    const ctx: ContextItem[] = selectContext(result.results, connection.promptK);
    setContext(ctx); setText(''); setThinking(0); setError(null); setOmitted([]);
    setJudge({ status: 'idle' }); setCopyMsg(''); setElapsed(null);
    setAnswerId(crypto.randomUUID()); setStatus('generating');
    const started = performance.now();
    const live = () => active.current === ticket;
    let answer = '';
    try {
      const messages = buildMessages({ question: result.query, context: ctx, weak: result.weakEvidence,
        calcText: calc ? formatCalcForPrompt(calc, ctx.map((c) => c.id)) : null });
      const r = await streamWithFallback({
        baseUrl: connection.baseUrl, key: connection.key, model: connection.model, messages, signal: ctrl.signal,
        // temperature 0 + max_tokens 1500: exp1 removed runaway repetition and mixed scripts (see README 실험 결과).
        extraBody: { ...ANSWER_SAMPLING, ...(connection.fastMode ? { chat_template_kwargs: { enable_thinking: false } } : {}) },
        onDelta: (_d: string, full: string) => { if (live()) setText(full); },
        onReasoning: (t: string) => { if (live()) setThinking((n) => n + t.length); },
      });
      answer = r.text;
      if (!live()) return;
      setText(answer); setOmitted(r.omittedOptions); setStatus('done');
      setElapsed(Math.round(performance.now() - started));
    } catch (e: any) {
      if (!live()) return;
      setText(e?.partialText ?? '');
      setElapsed(Math.round(performance.now() - started));
      if (e?.kind === 'aborted') { setStatus('stopped'); setJudge({ status: 'skipped', error: '중지된 답변은 자동 판정하지 않습니다.' }); return; }
      setStatus('error'); setError({ kind: e?.kind ?? 'unknown', message: e?.message ?? String(e) });
      setJudge({ status: 'skipped', error: '답변이 완성되지 않아 자동 판정하지 않았습니다.' });
      return;
    }
    if (!answer.trim()) { setJudge({ status: 'error', error: '빈 답변이라 판정하지 않았습니다.' }); return; }
    setJudge({ status: 'running' });
    try {
      const j = await runJudge({ baseUrl: connection.baseUrl, key: connection.key, model: connection.model,
        question: result.query, context: ctx, answer, signal: ctrl.signal });
      if (live()) setJudge({ status: 'done', result: j.result, raw: j.raw, input: j.input, omitted: j.omittedOptions });
    } catch (e: any) {
      if (live()) setJudge({ status: 'error', error: e?.message ?? String(e), raw: e?.raw, input: e?.input });
    }
  };

  useEffect(() => {
    if (configured) generate();
    else setStatus('idle');
    return () => controller.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  const stop = () => controller.current?.abort();
  const citations = extractCitations(text, context.map((c) => c.id));
  const byId = new Map(context.map((c) => [c.id, c]));
  const chunkOf = (id: string) => result.results.find((r) => r.chunk.id === id)?.chunk;
  const refusal = looksLikeRefusal(text);
  const citedKey = citations.cited.join(',');
  const contextKey = context.map((c) => c.id).join(',');
  useEffect(() => {
    onUse?.({ contextIds: contextKey ? contextKey.split(',') : [], citedIds: citedKey ? citedKey.split(',') : [] });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [citedKey, contextKey]);
  const settingsButton = onOpenSettings && <button type="button" className="secondary" onClick={onOpenSettings}>연결 설정 열기</button>;

  const calcBox = calc && <div className="calc-box" role="note">
    <h3>앱 계산기 결과 <span className="note">(코드로 계산 · 모델이 계산하지 않음)</span></h3>
    <p className="calc-result">{calc.title}: <strong>{calc.result}</strong></p>
    <ul>{calc.steps.map((s) => <li key={s}>{s}</li>)}</ul>
    <p className="note">전제</p><ul className="note">{calc.assumptions.map((a) => <li key={a}>{a}</li>)}</ul>
    <p className="note">근거: {calc.evidence.join(', ')} · 질문에서 숫자를 읽어 계산했습니다. 전제가 실제와 다르면 결과도 달라집니다.</p>
  </div>;

  if (!configured) {
    return <section className="answer-card" aria-labelledby="answer-heading"><h2 id="answer-heading">답변</h2>
      {calcBox}
      <p className="note">답변 모델이 연결되지 않아 근거 검색만 했습니다. 찾은 근거는 왼쪽 목록에서 볼 수 있습니다.</p>
      {settingsButton}</section>;
  }

  return <section className="answer-card" aria-labelledby="answer-heading" aria-busy={status === 'generating'}>
    <div className="answer-head">
      <div><h2 id="answer-heading">답변</h2>
        <p className="note">{connection.model} · 근거 {context.length}개로 작성
          {result.weakEvidence ? ' · "근거 부족" 지시 포함' : ''}
          {elapsed != null ? ` · ${(elapsed / 1000).toFixed(1)}초` : ''}
          {omitted.length ? ` · 서버가 거부해 뺀 옵션: ${omitted.join(', ')}` : ''}</p></div>
      <div className="answer-actions">
        {status === 'generating'
          ? <button type="button" className="secondary" onClick={stop}>답변 중지</button>
          : <button type="button" className="secondary" onClick={generate}>다시 생성</button>}
      </div>
    </div>

    {calcBox}
    {status === 'generating' && !text && <p className="progress-line" role="status">
      <span className="indicator pulse" />{thinking ? `모델이 생각 중… (${thinking}자)` : '답변을 기다리는 중…'}</p>}

    {text && <div className={`answer-text ${refusal ? 'refusal' : ''}`} aria-live="polite">
      <AnswerText text={text} known={byId} onOpen={(id) => { const c = chunkOf(id); if (c) onOpenChunk(c); }} />
      {status === 'generating' && <span className="cursor" aria-hidden="true">▍</span>}
    </div>}

    {status === 'stopped' && <p className="weak-banner" role="status">답변을 중지했습니다. 여기까지 받은 내용과 출처는 그대로 둡니다.</p>}
    {status === 'error' && error && <div className="error-banner" role="alert">
      <strong>답변을 완성하지 못했습니다.</strong><p>{error.message}</p>
      {KIND_HINT[error.kind] && <p>{KIND_HINT[error.kind]}</p>}
      {text && <p>여기까지 받은 부분 답변은 위에 그대로 둡니다.</p>}
      <div className="banner-actions"><button type="button" className="secondary" onClick={generate}>다시 시도</button>
        {SETTINGS_KINDS.has(error.kind) && settingsButton}</div></div>}

    {(text || status !== 'generating') && context.length > 0 && <div className="evidence-split">
      <div className="split-box">
        <h3>① 출처 확인 <span className="note">(답변 문장이 어디서 왔는지)</span></h3>
        {refusal && <p className="refusal-note">답변이 "자료에서 찾을 수 없음"으로 시작했습니다.</p>}
        <p>인용한 근거 <strong>{citations.cited.length}</strong>개
          {citations.unknown.length ? <> · <span className="bad-text">프롬프트에 없던 ID {citations.unknown.length}개: {citations.unknown.join(', ')}</span></> : ' · 프롬프트에 없던 ID 없음'}</p>
        <ul className="cite-list">{citations.cited.map((id) => { const c = byId.get(id)!; return <li key={id}>
          <button type="button" className="chip" onClick={() => { const ch = chunkOf(id); if (ch) onOpenChunk(ch); }}>{id}</button>
          <span>{c.section}</span><a href={c.url} target="_blank" rel="noopener noreferrer">원문 ↗</a></li>; })}</ul>
        {!citations.cited.length && !refusal && text && <p className="bad-text">인용 표시가 없는 답변입니다. 근거를 직접 대조하세요.</p>}
        <p className="note">인용 표시는 답변이 그 조문을 가리켰다는 뜻일 뿐, 내용이 조문과 일치한다는 보증이 아닙니다.</p>
      </div>
      <div className="split-box">
        <h3>② 자동 판정 <span className="note">(LLM-as-a-Judge · 같은 서버·모델)</span></h3>
        <JudgeView judge={judge} />
        {(judge.input || judge.result) && <div className="export-actions">
          {judge.input && <button type="button" className="text-button" onClick={() => copy(judge.input, setCopyMsg, '판정 입력 JSON')}>판정 입력 JSON 복사</button>}
          {judge.result && <button type="button" className="text-button" onClick={() => copy({ result: judge.result, omittedOptions: judge.omitted, raw: judge.raw }, setCopyMsg, '판정 결과 JSON')}>판정 결과 JSON 복사</button>}
          <span className="note" role="status">{copyMsg}</span></div>}
      </div>
    </div>}

    {status !== 'generating' && text && <FeedbackForm key={answerId} store={store} onSaved={onSaved}
      entry={{ answerId, question: result.query, answer: text, citedIds: citations.cited, contextIds: context.map((c) => c.id),
        settings: { model: connection.model, promptK: connection.promptK, corpusDigest, generationStatus: status },
        judge: judge.result ?? null, judgeError: judge.status === 'error' ? judge.error : null }} />}
  </section>;
}

/** Inline: [ID] citations become buttons (unknown IDs are flagged), **bold** becomes <strong>. */
function Inline({ text, known, onOpen }: { text: string; known: Map<string, unknown>; onOpen: (id: string) => void }) {
  const parts = text.split(/(\[[A-Z][A-Z0-9-]*(?:\s*[,，·]\s*[A-Z][A-Z0-9-]*)*\])/g);
  return <>{parts.map((part, i) => {
    const m = part.match(/^\[(.*)\]$/);
    if (!m) return <Fragment key={i}>{part.split(/(\*\*[^*]+\*\*)/g).map((s, j) =>
      /^\*\*[^*]+\*\*$/.test(s) ? <strong key={j}>{s.slice(2, -2)}</strong> : <Fragment key={j}>{s}</Fragment>)}</Fragment>;
    return <Fragment key={i}>{m[1].split(/\s*[,，·]\s*/).map((id) => known.has(id)
      ? <button key={id} type="button" className="cite" onClick={() => onOpen(id)} title="근거 원문 열기">{id}</button>
      : <mark key={id} className="bad-cite" title="프롬프트에 없던 ID">{id}?</mark>)}</Fragment>;
  })}</>;
}

/** Light Markdown for model answers: headings, bullet/numbered lists, paragraphs. No HTML is ever injected. */
function AnswerText({ text, known, onOpen }: { text: string; known: Map<string, unknown>; onOpen: (id: string) => void }) {
  const blocks: { kind: 'h' | 'p' | 'ul' | 'ol' | 'hr'; items: string[] }[] = [];
  for (const raw of text.split('\n')) {
    const line = raw.trimEnd();
    const h = line.match(/^\s*#{1,6}\s+(.*)$/);
    const ul = line.match(/^\s*[-*•]\s+(.*)$/);
    const ol = line.match(/^\s*\d+[.)]\s+(.*)$/);
    const last = blocks[blocks.length - 1];
    if (!line.trim()) { blocks.push({ kind: 'p', items: [] }); continue; }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { blocks.push({ kind: 'hr', items: [] }); continue; }
    if (h) { blocks.push({ kind: 'h', items: [h[1]] }); continue; }
    if (ul) { if (last?.kind === 'ul') last.items.push(ul[1]); else blocks.push({ kind: 'ul', items: [ul[1]] }); continue; }
    if (ol) { if (last?.kind === 'ol') last.items.push(ol[1]); else blocks.push({ kind: 'ol', items: [ol[1]] }); continue; }
    if (last?.kind === 'p' && last.items.length) last.items.push(line.trim());
    else blocks.push({ kind: 'p', items: [line.trim()] });
  }
  const inline = (s: string) => <Inline text={s} known={known} onOpen={onOpen} />;
  return <div className="answer-body">{blocks.filter((b) => b.kind === 'hr' || b.items.length).map((b, i) => {
    if (b.kind === 'h') return <h4 key={i}>{inline(b.items[0])}</h4>;
    if (b.kind === 'hr') return <hr key={i} />;
    if (b.kind === 'ul') return <ul key={i}>{b.items.map((t, j) => <li key={j}>{inline(t)}</li>)}</ul>;
    if (b.kind === 'ol') return <ol key={i}>{b.items.map((t, j) => <li key={j}>{inline(t)}</li>)}</ol>;
    return <p key={i}>{b.items.map((t, j) => <Fragment key={j}>{j > 0 && <br />}{inline(t)}</Fragment>)}</p>;
  })}</div>;
}

function JudgeView({ judge }: { judge: JudgeState }) {
  if (judge.status === 'idle') return <p className="note">답변이 끝나면 판정합니다.</p>;
  if (judge.status === 'running') return <p className="progress-line" role="status"><span className="indicator pulse" />판정 중…</p>;
  if (judge.status === 'skipped') return <p className="note">{judge.error}</p>;
  if (judge.status === 'error') return <p className="bad-text" role="status">판정 실패(judgeError): {judge.error} · 답변과 출처는 그대로 유지됩니다.</p>;
  const r = judge.result;
  const flag = (ok: boolean, label: string) => <span className={`flag ${ok ? 'yes' : 'no'}`}>{label} {ok ? '예' : '아니오'}</span>;
  return <div className="judge-view">
    <div className="judge-score"><strong>{r.score}</strong><span>/100</span></div>
    <div className="flags">{flag(r.grounded, '근거 기반')}{flag(r.noHalluc, '지어낸 내용 없음')}{flag(r.cited, '[ID] 표시')}
      <span className={`flag ${r.refusal ? 'warn' : 'neutral'}`}>거절 {r.refusal ? '예' : '아니오'}</span></div>
    <p className="judge-comment">{r.comment}</p>
    {judge.omitted?.length ? <p className="note">서버가 거부해 뺀 판정 옵션: {judge.omitted.join(', ')}</p> : null}
    <p className="note">같은 모델이 스스로 채점한 값입니다. 법률적 정확성·적용 가능성을 보증하지 않습니다.</p>
  </div>;
}

function FeedbackForm({ entry, store, onSaved }: { entry: any; store: FeedbackStore; onSaved: () => void }) {
  const [helpful, setHelpful] = useState('');
  const [fluency, setFluency] = useState('unsure');
  const [groundedness, setGroundedness] = useState('unsure');
  const [comment, setComment] = useState('');
  const [consent, setConsent] = useState(store.hasConsent());
  const [msg, setMsg] = useState('');
  const save = () => {
    try {
      if (!consent) throw new Error('저장 동의에 체크해야 이 기기에 저장됩니다.');
      store.setConsent(true);
      store.save({ ...entry, helpful, fluency, groundedness, comment });
      setMsg('이 브라우저에 저장했습니다. 아래 "저장된 피드백"에서 자동 판정과 함께 볼 수 있습니다.'); onSaved();
    } catch (e: any) { setMsg(e?.message ?? String(e)); }
  };
  const radio = (name: string, value: string, current: string, set: (v: string) => void, label: string) =>
    <label className="radio"><input type="radio" name={`${name}-${entry.answerId}`} value={value} checked={current === value} onChange={() => set(value)} />{label}</label>;
  return <details className="split-box feedback-box">
    <summary>이 답변 평가하기 <span className="note">(선택 · 이 브라우저에만 저장)</span></summary>
    <fieldset><legend>이 답변이 도움이 됐나요?</legend>
      {radio('helpful', 'up', helpful, setHelpful, '👍 도움 됨')}{radio('helpful', 'down', helpful, setHelpful, '👎 아쉬움')}</fieldset>
    <fieldset><legend>문장이 읽기 자연스러웠나요?</legend>
      {radio('fluency', 'natural', fluency, setFluency, '자연스러움')}{radio('fluency', 'awkward', fluency, setFluency, '어색함')}{radio('fluency', 'unsure', fluency, setFluency, '모르겠음')}</fieldset>
    <fieldset><legend>출처 원문을 열어 답변 내용을 확인했나요?</legend>
      {radio('grounded', 'verified', groundedness, setGroundedness, '원문과 일치 확인')}{radio('grounded', 'not_verified', groundedness, setGroundedness, '원문과 다름')}{radio('grounded', 'unsure', groundedness, setGroundedness, '확인 안 함')}</fieldset>
    <p className="note">문장이 자연스러워도 출처가 있는 답이라는 뜻은 아닙니다. 두 질문을 따로 답해 주세요.</p>
    <label className="comment-label">의견(선택, 1000자)
      <textarea rows={2} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="실제 직원 이름·급여 등 개인정보는 적지 마세요." /></label>
    <label className="checkbox"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
      질문·답변·판정 결과·내 평가를 이 브라우저(localStorage)에만 저장하는 데 동의합니다. 서버로 보내지 않으며 API 키는 저장하지 않습니다.</label>
    <button type="button" onClick={save} disabled={!helpful}>피드백 저장</button>
    <span className="note" role="status"> {msg}</span>
  </details>;
}
