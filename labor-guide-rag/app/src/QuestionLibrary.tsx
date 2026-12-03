import { QUESTION_COUNT, QUESTION_GROUPS, type QuestionDomain } from './questions';

interface Props {
  selected: QuestionDomain | 'all'; onSelectGroup: (id: QuestionDomain | 'all') => void;
  onSelect: (question: string) => void; disabled: boolean;
}

export function DomainIcon({ domain }: { domain: QuestionDomain }) {
  const paths = {
    A: 'M8 4h8v3H8z M7 5H5v16h14V5h-2 M8 11h8 M8 15h8',
    B: 'M4 6h16v15H4z M8 3v6 M16 3v6 M4 11h16 M9 15h6 M12 13v5',
    C: 'M3 10l9-6 9 6 M5 11v8 M10 11v8 M14 11v8 M19 11v8 M3 21h18',
  };
  return <svg viewBox="0 0 24 24" width="21" height="21" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={paths[domain]} /></svg>;
}

export default function QuestionLibrary({ selected, onSelectGroup, onSelect, disabled }: Props) {
  const groups = QUESTION_GROUPS.filter((g) => selected === 'all' || g.id === selected);
  return <section className="question-library" aria-label="추천 질문 모음">
    <div className="question-filters" role="group" aria-label="추천 질문 분야">
      <button type="button" aria-pressed={selected === 'all'} onClick={() => onSelectGroup('all')}>전체 {QUESTION_COUNT}</button>
      {QUESTION_GROUPS.map((g) => <button type="button" key={g.id} aria-pressed={selected === g.id} onClick={() => onSelectGroup(g.id)}>{g.name} {g.questions.length}</button>)}
    </div>
    <p className="note library-tip">궁금한 질문을 고른 뒤 내용을 바꿔 질문하세요. 답변을 본 뒤에도 이 목록을 다시 열 수 있습니다.</p>
    {groups.map((g) => <section className="question-category" data-domain={g.id} key={g.id}>
      <h3><span className={`domain-badge domain-${g.id}`}>{g.id}</span>{g.name}<span>{g.questions.length}개</span></h3>
      <p className="note">{g.description}</p>
      {g.id === 'C' && <p className="policy-hint">2026년 공식 안내책자 기준 · 신청 전 최신 공고 재확인</p>}
      <ul>{g.questions.map((q) => <li key={q.id}><button type="button" disabled={disabled} title={q.question} onClick={() => onSelect(q.question)}>
        <strong>{q.title}</strong><span>{q.question}</span>
      </button></li>)}</ul>
    </section>)}
  </section>;
}

export function QuestionStarters({ onSelect, onBrowse, disabled }: {
  onSelect: (question: string) => void; onBrowse: (domain: QuestionDomain) => void; disabled: boolean;
}) {
  return <section className="starter-groups" aria-label="분야별 추천 질문">
    {QUESTION_GROUPS.map((g) => <section className="starter-group" data-domain={g.id} key={g.id}>
      <div className="starter-heading"><span className={`domain-badge domain-${g.id}`}><DomainIcon domain={g.id} /></span><h3>{g.name}</h3><span>{g.questions.length}개</span></div>
      <p>{g.description}</p>
      <ul>{g.questions.slice(0, 3).map((q) => <li key={q.id}><button type="button" disabled={disabled} title={q.question} onClick={() => onSelect(q.question)}>{q.title}<span aria-hidden="true">↗</span></button></li>)}</ul>
      <button type="button" className="text-button" onClick={() => onBrowse(g.id)}>{g.name} 질문 모두 보기 →</button>
    </section>)}
  </section>;
}
