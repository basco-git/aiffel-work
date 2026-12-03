import type { FeedbackStore } from './feedbackStore';

const HELPFUL: Record<string, string> = { up: '👍 도움 됨', down: '👎 아쉬움' };
const FLUENCY: Record<string, string> = { natural: '자연스러움', awkward: '어색함', unsure: '모르겠음' };
const GROUNDED: Record<string, string> = { verified: '원문 일치 확인', not_verified: '원문과 다름', unsure: '확인 안 함' };

export default function FeedbackPanel({ store, version, onChange, onClose }: {
  store: FeedbackStore; version: number; onChange: () => void; onClose?: () => void;
}) {
  void version; // re-render trigger after saves/deletes
  const records = [...store.list()].reverse();
  const exportJson = () => {
    const url = URL.createObjectURL(new Blob([store.exportJson()], { type: 'application/json' }));
    const a = document.createElement('a'); a.href = url; a.download = `labor-rag-feedback-${new Date().toISOString().slice(0, 10)}.json`; a.click();
    URL.revokeObjectURL(url);
  };
  const clearAll = () => {
    if (window.confirm(`이 브라우저에 저장된 피드백 ${records.length}건을 모두 삭제할까요? 되돌릴 수 없습니다.`)) { store.clear(); onChange(); }
  };
  return <section className="feedback-panel" aria-labelledby="feedback-heading">
    <div className="result-head"><div><p className="eyebrow">내 평가 × 자동 판정</p>
      <h2 id="feedback-heading">저장된 피드백 <span>{records.length}</span></h2></div>
      <div className="export-actions">
        <button type="button" className="text-button" onClick={exportJson} disabled={!records.length}>JSON 내보내기</button>
        <button type="button" className="text-button danger" onClick={clearAll} disabled={!records.length}>전체 삭제</button>
        {onClose && <button type="button" className="secondary" onClick={onClose}>닫기</button>}
      </div></div>
    <p className="note">이 브라우저에만 저장됩니다. 다른 기기·사람의 피드백과 자동으로 합쳐지지 않으니 모으려면 JSON을 내보내세요.</p>
    {!records.length ? <p className="note">아직 저장된 피드백이 없습니다. 답변 아래 "이 답변 평가하기"에서 남길 수 있습니다.</p> :
      <div className="table-wrap"><table className="feedback-table">
        <thead><tr><th>질문</th><th>사람: 도움</th><th>사람: 자연스러움</th><th>사람: 근거 확인</th><th>자동 판정</th><th>인용</th><th></th></tr></thead>
        <tbody>{records.map((r: any) => <tr key={r.answerId}>
          <td title={r.question}>{r.question.slice(0, 40)}{r.question.length > 40 ? '…' : ''}{r.comment ? <div className="note">“{r.comment.slice(0, 60)}”</div> : null}</td>
          <td>{HELPFUL[r.helpful]}</td><td>{FLUENCY[r.fluency]}</td><td>{GROUNDED[r.groundedness]}</td>
          <td>{r.judge ? <>{r.judge.score}점 · 근거 {r.judge.grounded ? '예' : '아니오'} · 거절 {r.judge.refusal ? '예' : '아니오'}</> : <span className="note">{r.judgeError ? '판정 실패' : '판정 없음'}</span>}</td>
          <td>{r.citedIds.length}개</td>
          <td><button type="button" className="text-button danger" onClick={() => { store.remove(r.answerId); onChange(); }} aria-label={`${r.question.slice(0, 20)} 피드백 삭제`}>삭제</button></td>
        </tr>)}</tbody></table></div>}
  </section>;
}
