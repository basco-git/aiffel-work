import { useState } from 'react';
import { listModels, normalizeBaseUrl } from '../shared/llm.mjs';

export interface Connection { baseUrl: string; key: string; model: string; promptK: number; fastMode: boolean }
export type ConnectionCheck =
  | { state: 'idle' } | { state: 'checking' }
  | { state: 'ok'; models: string[]; modelFound: boolean }
  | { state: 'error'; kind: string; message: string };

const SAVED = 'labor-rag-connection-v1';
// Facilitator-run Colab tunnel; changes whenever Colab/ngrok restarts (set in the UI if so).
export const DEFAULT_BASE_URL = 'https://gaming-finlike-directive.ngrok-free.dev/v1';
export const DEFAULT_MODEL = 'cyankiwi/Qwen3.5-4B-AWQ-4bit';
export const GEMINI_BASE_URL = 'https://generativelanguage.googleapis.com/v1beta/openai';
export const GEMINI_MODEL = 'gemini-3.5-flash-lite';

/** Connection presets. Selecting one fills address/model and clears the in-memory key. */
export const PRESETS = [
  { id: 'facilitator', label: '퍼실리테이터 서버 (Qwen 4B)', baseUrl: DEFAULT_BASE_URL, model: DEFAULT_MODEL,
    keyPlaceholder: '아무 값(예: local)',
    note: '키 없이 바로 쓸 수 있습니다. Colab 서버가 꺼져 있거나 주소가 바뀌면 연결되지 않습니다.' },
  { id: 'gemini', label: 'Gemini (본인 API 키)', baseUrl: GEMINI_BASE_URL, model: GEMINI_MODEL,
    keyPlaceholder: 'Google AI Studio에서 발급한 키',
    note: '평가에서 답변 품질이 가장 좋았던 설정입니다. 키는 이 탭의 메모리에만 있고 저장하지 않습니다(새로고침하면 다시 입력). 무료 등급에서는 입력이 Google 서비스 개선에 쓰일 수 있습니다.' },
] as const;
export type PresetId = (typeof PRESETS)[number]['id'] | 'custom';
export function presetOf(c: Pick<Connection, 'baseUrl'>): PresetId {
  const url = c.baseUrl.trim().replace(/\/+$/, '');
  return PRESETS.find((p) => p.baseUrl === url)?.id ?? 'custom';
}

/** Only the address, model name and settings are persisted. The key stays in memory. */
export function loadConnection(): Connection {
  try {
    const v = JSON.parse(localStorage.getItem(SAVED) ?? '{}');
    return { baseUrl: typeof v.baseUrl === 'string' ? v.baseUrl : DEFAULT_BASE_URL,
      model: typeof v.model === 'string' ? v.model : DEFAULT_MODEL, key: '',
      promptK: Number.isInteger(v.promptK) && v.promptK >= 1 && v.promptK <= 15 ? v.promptK : 8,
      fastMode: v.fastMode !== false };
  } catch { return { baseUrl: DEFAULT_BASE_URL, model: DEFAULT_MODEL, key: '', promptK: 8, fastMode: true }; }
}
function persist(c: Connection) {
  localStorage.setItem(SAVED, JSON.stringify({ baseUrl: c.baseUrl, model: c.model, promptK: c.promptK, fastMode: c.fastMode }));
}

/** Short label for the top-bar chip. */
export function connectionLabel(c: Connection): string {
  const p = presetOf(c);
  if (p === 'facilitator') return 'Qwen 4B (퍼실리테이터)';
  if (p === 'gemini') return c.key ? `Gemini · ${c.model}` : 'Gemini (키 필요)';
  if (c.baseUrl.includes('battery-refusal-riches.ngrok-free.dev')) return '개인 Colab · Qwen 4B';
  return c.baseUrl.trim() ? (c.model.trim() || '모델명 없음') : '미설정';
}

export default function ConnectionPanel({ value, onChange, check, onCheck, onClose }: {
  value: Connection; onChange: (c: Connection) => void; check: ConnectionCheck; onCheck: (c: ConnectionCheck) => void;
  onClose?: () => void;
}) {
  const [advanced, setAdvanced] = useState(false);
  const preset = presetOf(value);
  const activePreset = PRESETS.find((p) => p.id === preset);
  const update = (patch: Partial<Connection>) => {
    const next = { ...value, ...patch };
    onChange(next); persist(next);
    if ('baseUrl' in patch || 'model' in patch || 'key' in patch) onCheck({ state: 'idle' });
  };
  const verify = async () => {
    onCheck({ state: 'checking' });
    try {
      normalizeBaseUrl(value.baseUrl);
      const models = await listModels({ baseUrl: value.baseUrl, key: value.key });
      onCheck({ state: 'ok', models, modelFound: models.includes(value.model) });
    } catch (error: any) {
      onCheck({ state: 'error', kind: error?.kind ?? 'unknown', message: error?.message ?? String(error) });
    }
  };
  return <section className="connection-card">
    <div className="connection-head">
      <div><h2 id="connection-heading">답변 모델 연결</h2>
        <p className="note">검색은 브라우저 안에서 하고, 답변을 만들 때만 아래 서버로 질문과 근거를 보냅니다.</p></div>
      {onClose && <button type="button" className="secondary" onClick={onClose}>닫기</button>}
    </div>
    <ConnectionStatus check={check} model={value.model} />
    <div className="connection-grid">
      <fieldset className="preset-group">
        <legend>연결 방식</legend>
        {PRESETS.map((p) => <label key={p.id} className="checkbox">
          <input type="radio" name="preset" value={p.id} checked={preset === p.id}
            onChange={() => update({ baseUrl: p.baseUrl, model: p.model, key: '' })} />{p.label}</label>)}
        <label className="checkbox"><input type="radio" name="preset" value="custom" checked={preset === 'custom'}
          onChange={() => update({ baseUrl: '', key: '' })} />직접 입력 (OpenAI 호환 서버)</label>
        {activePreset && <p className="note preset-note">{activePreset.note}
          {activePreset.id === 'gemini' && <> 키 발급: <a href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">Google AI Studio</a></>}</p>}
      </fieldset>
      <label>API 주소 (/v1까지)
        <input type="url" value={value.baseUrl} onChange={(e) => update({ baseUrl: e.target.value })} placeholder="https://…/v1" spellCheck={false} /></label>
      <label>API 키 (메모리에만 보관, 저장하지 않음)
        <input type="password" value={value.key} onChange={(e) => update({ key: e.target.value })} placeholder={activePreset?.keyPlaceholder ?? '서버가 요구하면 입력'} autoComplete="off" /></label>
      <label>모델명
        <input type="text" value={value.model} onChange={(e) => update({ model: e.target.value })} spellCheck={false} /></label>
      <button type="button" className="text-button advanced-toggle" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}>
        {advanced ? '고급 설정 닫기' : '고급 설정 (근거 개수·빠른 답변)'}</button>
      {advanced && <>
        <label>프롬프트에 넣을 근거 개수
          <input type="number" min={1} max={15} value={value.promptK}
            onChange={(e) => { const n = Number(e.target.value); if (Number.isInteger(n) && n >= 1 && n <= 15) update({ promptK: n }); }} /></label>
        <label className="checkbox"><input type="checkbox" checked={value.fastMode} onChange={(e) => update({ fastMode: e.target.checked })} />
          빠른 답변(모델 추론 단계 끄기 · 서버가 거부하면 자동으로 빼고 재시도)</label>
      </>}
      <div className="connection-actions">
        <button type="button" onClick={verify} disabled={check.state === 'checking'}>{check.state === 'checking' ? '확인 중…' : '연결 확인'}</button>
        <span className="note">질문과 검색된 근거가 위 서버로 전송됩니다{preset === 'gemini' ? '(Google)' : ''}. 실제 직원 이름·급여 등 개인정보를 넣지 마세요.</span>
      </div>
    </div>
  </section>;
}

function ConnectionStatus({ check, model }: { check: ConnectionCheck; model: string }) {
  if (check.state === 'idle') return <p className="conn-status idle" role="status">연결을 확인하지 않았습니다. 질문하면 그때 연결을 시도합니다.</p>;
  if (check.state === 'checking') return <p className="conn-status idle" role="status">서버에 연결하는 중…</p>;
  if (check.state === 'error') return <p className="conn-status bad" role="status"><strong>연결 실패</strong> · {check.message}</p>;
  return <p className="conn-status ok" role="status"><strong>서버 연결됨</strong> · {check.modelFound
    ? <>모델 <code>{model}</code> 확인</>
    : <span className="bad-text">모델 <code>{model}</code>이 목록에 없습니다. 사용 가능: {check.models.join(', ') || '(없음)'}</span>}</p>;
}
