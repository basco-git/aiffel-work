import { QUESTION_COUNT, QUESTION_GROUPS, type QuestionDomain } from './questions';

const ICON_PATHS: Record<QuestionDomain, string> = {
  contract: 'M7 3h7l4 4v14H7z M14 3v4h4 M9.5 12h5 M9.5 16h5',
  wage: 'M3 7h18v10H3z M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z M6 10v4 M18 10v4',
  leave: 'M4 6h16v15H4z M8 3v4 M16 3v4 M4 11h16 M8 15h3',
  harassment: 'M12 3l7 3v5c0 5-3 8.5-7 10-4-1.5-7-5-7-10V6z M9 12l2 2 4-4',
  maternity: 'M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z',
  support: 'M3 10l9-6 9 6 M5 11v8 M10 11v8 M14 11v8 M19 11v8 M3 21h18',
};

export function DomainIcon({ domain }: { domain: QuestionDomain }) {
  return <svg viewBox="0 0 24 24" width="21" height="21" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={ICON_PATHS[domain]} /></svg>;
}

interface PickerProps {
  selected: QuestionDomain | 'all'; onSelectGroup: (id: QuestionDomain | 'all') => void;
  onSelect: (question: string) => void; onClose: () => void; disabled: boolean;
}

/** Content of the recommended-question popup: topic tabs + question cards. Picking a question closes the popup. */
export default function QuestionLibrary({ selected, onSelectGroup, onSelect, onClose, disabled }: PickerProps) {
  const groups = QUESTION_GROUPS.filter((g) => selected === 'all' || g.id === selected);
  return <div className="picker">
    <div className="picker-head">
      <div><h2 id="questions-heading">추천 질문</h2>
        <p className="note">질문을 누르면 입력창에 채워지고 이 창이 닫힙니다. 상황에 맞게 고쳐서 보내세요.</p></div>
      <button type="button" className="picker-close" aria-label="추천 질문 닫기" onClick={onClose}>✕</button>
    </div>
    <div className="picker-tabs" role="group" aria-label="추천 질문 분야">
      <button type="button" aria-pressed={selected === 'all'} onClick={() => onSelectGroup('all')}>전체 <span>{QUESTION_COUNT}</span></button>
      {QUESTION_GROUPS.map((g) => <button type="button" key={g.id} data-domain={g.id} aria-pressed={selected === g.id} onClick={() => onSelectGroup(g.id)}>
        <DomainIcon domain={g.id} />{g.name} <span>{g.questions.length}</span></button>)}
    </div>
    <div className="picker-body question-library" aria-label="추천 질문 모음">
      {groups.map((g) => <section className="question-category" data-domain={g.id} key={g.id}>
        <h3><span className={`domain-badge domain-${g.id}`}><DomainIcon domain={g.id} /></span>{g.name}<small>{g.description}</small></h3>
        {g.id === 'support' && <p className="policy-hint">2026년 공식 안내책자 기준 · 신청 전 최신 공고 재확인</p>}
        <ul>{g.questions.map((q) => <li key={q.id}><button type="button" disabled={disabled} title={q.question} onClick={() => onSelect(q.question)}>
          <strong>{q.title}</strong><span>{q.question}</span>
        </button></li>)}</ul>
      </section>)}
    </div>
  </div>;
}

/** First-screen starters: the same number from every field so no field looks bigger than the others. */
export const STARTERS_PER_GROUP = 2;
export function QuestionStarters({ onSelect, onBrowse, disabled }: {
  onSelect: (question: string) => void; onBrowse: (domain: QuestionDomain) => void; disabled: boolean;
}) {
  return <section className="starter-groups" aria-label="분야별 추천 질문">
    {QUESTION_GROUPS.map((g) => <section className="starter-group" data-domain={g.id} key={g.id}>
      <div className="starter-heading"><span className={`domain-badge domain-${g.id}`}><DomainIcon domain={g.id} /></span><h3>{g.name}</h3><span>{g.questions.length}개</span></div>
      <ul>{g.questions.slice(0, STARTERS_PER_GROUP).map((q) => <li key={q.id}><button type="button" disabled={disabled} title={q.question} onClick={() => onSelect(q.question)}>{q.title}<span aria-hidden="true">↗</span></button></li>)}</ul>
      <button type="button" className="text-button" onClick={() => onBrowse(g.id)}>{g.name} 질문 모두 보기 →</button>
    </section>)}
  </section>;
}
