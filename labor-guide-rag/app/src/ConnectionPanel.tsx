import { useState } from 'react';
import { listModels, normalizeBaseUrl } from '../shared/llm.mjs';

export interface Connection { baseUrl: string; key: string; model: string; promptK: number; fastMode: boolean }
export type ConnectionCheck =
  | { state: 'idle' } | { state: 'checking' }
  | { state: 'ok'; models: string[]; modelFound: boolean }
  | { state: 'error'; kind: string; message: string };

const SAVED = 'labor-rag-connection-v1';
// Facilitator-run Colab tunnel; changes whenever Colab/ngrok restarts (set in the UI if so).
export const DEFAULT_BASE_URL = 'https://battery-refusal-riches.ngrok-free.dev/v1';
export const DEFAULT_MODEL = 'cyankiwi/Qwen3.5-4B-AWQ-4bit';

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

export default function ConnectionPanel({ value, onChange, check, onCheck }: {
  value: Connection; onChange: (c: Connection) => void; check: ConnectionCheck; onCheck: (c: ConnectionCheck) => void;
}) {
  const [open, setOpen] = useState(true);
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
  return <section className="connection-card" aria-labelledby="connection-heading">
    <div className="connection-head">
      <h2 id="connection-heading">답변 생성 API 연결</h2>
      <button type="button" className="text-button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? '접기' : '펼치기'}</button>
    </div>
    <ConnectionStatus check={check} model={value.model} />
    {open && <div className="connection-grid">
      <label>API 주소 (/v1까지)
        <input type="url" value={value.baseUrl} onChange={(e) => update({ baseUrl: e.target.value })} placeholder="https://…/v1" spellCheck={false} /></label>
      <label>API 키 (메모리에만 보관, 저장하지 않음)
        <input type="password" value={value.key} onChange={(e) => update({ key: e.target.value })} placeholder="Colab 서버는 아무 값(예: local)" autoComplete="off" /></label>
      <label>모델명
        <input type="text" value={value.model} onChange={(e) => update({ model: e.target.value })} spellCheck={false} /></label>
      <label>프롬프트에 넣을 근거 개수
        <input type="number" min={1} max={15} value={value.promptK}
          onChange={(e) => { const n = Number(e.target.value); if (Number.isInteger(n) && n >= 1 && n <= 15) update({ promptK: n }); }} /></label>
      <label className="checkbox"><input type="checkbox" checked={value.fastMode} onChange={(e) => update({ fastMode: e.target.checked })} />
        빠른 답변(모델 추론 단계 끄기 · 서버가 거부하면 자동으로 빼고 재시도)</label>
      <div className="connection-actions">
        <button type="button" onClick={verify} disabled={check.state === 'checking'}>{check.state === 'checking' ? '확인 중…' : '연결 확인'}</button>
        <span className="note">질문과 검색된 근거가 위 서버로 전송됩니다. 실제 직원 이름·급여 등 개인정보를 넣지 마세요.</span>
      </div>
    </div>}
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
