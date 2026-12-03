/** Human feedback kept only in this browser (no server). Keys are never stored. */
export const FEEDBACK_KEY = 'labor-rag-feedback-v1';
export const CONSENT_KEY = 'labor-rag-feedback-consent-v1';
const MAX_RECORDS = 500;
const HELPFUL = ['up', 'down'];
const FLUENCY = ['natural', 'awkward', 'unsure'];
const GROUNDED = ['verified', 'not_verified', 'unsure'];

export function createFeedbackStore(storage) {
  const read = () => {
    try { const v = JSON.parse(storage.getItem(FEEDBACK_KEY) ?? '[]'); return Array.isArray(v) ? v : []; }
    catch { return []; }
  };
  const write = (records) => storage.setItem(FEEDBACK_KEY, JSON.stringify(records.slice(-MAX_RECORDS)));
  return {
    hasConsent: () => storage.getItem(CONSENT_KEY) === 'yes',
    setConsent: (yes) => (yes ? storage.setItem(CONSENT_KEY, 'yes') : storage.removeItem(CONSENT_KEY)),
    list: read,
    save(entry) {
      if (storage.getItem(CONSENT_KEY) !== 'yes') throw new Error('저장 동의 후에만 피드백을 이 기기에 저장할 수 있습니다.');
      const record = sanitize(entry);
      write([...read().filter((r) => r.answerId !== record.answerId), record]);
      return record;
    },
    remove(answerId) { write(read().filter((r) => r.answerId !== answerId)); },
    clear() { storage.removeItem(FEEDBACK_KEY); },
    exportJson() {
      return JSON.stringify({ exportedAt: new Date().toISOString(), schema: 'labor-rag-feedback-v1',
        note: '사람 피드백과 자동 판정은 서로 다른 신호이며 법률 정확성을 보증하지 않습니다.', records: read() }, null, 2);
    },
  };
}

export function sanitize(entry) {
  if (!entry?.answerId) throw new Error('답변 ID가 없습니다.');
  if (!HELPFUL.includes(entry.helpful)) throw new Error('도움 여부를 선택하세요.');
  const pick = (v, allowed) => (allowed.includes(v) ? v : 'unsure');
  const comment = String(entry.comment ?? '').slice(0, 1000);
  return {
    answerId: entry.answerId,
    createdAt: entry.createdAt ?? new Date().toISOString(),
    question: String(entry.question ?? '').slice(0, 3000),
    answer: String(entry.answer ?? '').slice(0, 20000),
    citedIds: (entry.citedIds ?? []).map(String),
    contextIds: (entry.contextIds ?? []).map(String),
    settings: { model: entry.settings?.model ?? null, promptK: entry.settings?.promptK ?? null,
      corpusDigest: entry.settings?.corpusDigest ?? null, generationStatus: entry.settings?.generationStatus ?? null },
    judge: entry.judge ?? null,
    judgeError: entry.judgeError ?? null,
    helpful: entry.helpful,
    fluency: pick(entry.fluency, FLUENCY),
    groundedness: pick(entry.groundedness, GROUNDED),
    comment,
  };
}
