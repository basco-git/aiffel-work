import { createFeedbackStore } from '../shared/feedback.mjs';

export type FeedbackStore = ReturnType<typeof createFeedbackStore>;

/** localStorage may be blocked (private mode, policies); fall back to memory for the session. */
function safeStorage(): Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> {
  try {
    const probe = '__labor_rag_probe__';
    localStorage.setItem(probe, '1'); localStorage.removeItem(probe);
    return localStorage;
  } catch {
    const m = new Map<string, string>();
    return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => { m.set(k, String(v)); }, removeItem: (k) => { m.delete(k); } };
  }
}

export const feedbackStore: FeedbackStore = createFeedbackStore(safeStorage());
