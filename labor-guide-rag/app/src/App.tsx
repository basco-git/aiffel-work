import { useEffect, useRef, useState, type ReactNode, type CSSProperties } from 'react';
import type { Chunk, CorpusInfo, SearchResult } from './types';
import ConnectionPanel, { connectionLabel, loadConnection, type Connection, type ConnectionCheck } from './ConnectionPanel';
import AnswerPanel, { type AnswerUse } from './AnswerPanel';
import FeedbackPanel from './FeedbackPanel';
import { feedbackStore } from './feedbackStore';
import QuestionLibrary, { DomainIcon, QuestionStarters } from './QuestionLibrary';
import { QUESTION_COUNT, QUESTION_GROUPS, type QuestionDomain } from './questions';
import counselorLogo from '../../imge/공인노무사 아이콘.svg';

declare global { interface Window { questionVector?: number[] } }
const isLaw = (chunk: Chunk) => (chunk.source_type ?? '법령') === '법령';
const versionLabel = (chunk: Chunk) => isLaw(chunk)
  ? `법령 버전 시행일 ${dateLabel(chunk.version_effective_date)}`
  : `${chunk.source_type} · ${chunk.version_effective_date}`;
const statusLabel = (status: string) => status === 'source_checked_pending_domain_review'
  ? '원문 대조 완료 · 전문가 검토 전'
  : status === 'verbatim_extract_unreviewed' ? '원문 기계 추출 · 사람 검토 전' : status;
const dateLabel = (value: string) => /^\d{8}$/.test(value)
  ? `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}` : value;
/** "근로기준법 제60조(연차 유급휴가)" → law name and article label on separate lines in the list. */
const splitSection = (section: string) => {
  const m = section.match(/^(.*?)\s+(제\d+조.*|별표.*)$/);
  return m ? { law: m[1], article: m[2] } : { law: '', article: section };
};

/** Chunk text without its first (title) line and the warning lines, which the dialog already shows above. */
const sourceBody = (chunk: Chunk) => {
  const lines = chunk.text.split('\n').slice(1).filter((l) => !(chunk.warnings ?? []).includes(l));
  return lines.join('\n').trim() || chunk.text;
};

function download(name: string, value: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }));
  const link = document.createElement('a'); link.href = url; link.download = name; link.click();
  URL.revokeObjectURL(url);
}

/** Native modal dialog; content is rendered only while open so labels never collide between dialogs. */
function Modal({ open, onClose, labelledBy, className, children }: {
  open: boolean; onClose: () => void; labelledBy: string; className?: string; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const downOutside = useRef(false);
  useEffect(() => {
    const d = ref.current; if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  // Clicking the dimmed area outside the box closes it. Both press and release must be outside, so
  // selecting text inside and releasing over the backdrop does not close the popup by accident.
  const outside = (e: React.MouseEvent<HTMLDialogElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  return <dialog ref={ref} className={className} onClose={onClose} aria-labelledby={labelledBy}
    onMouseDown={(e) => { downOutside.current = outside(e); }}
    onClick={(e) => { if (downOutside.current && outside(e)) onClose(); downOutside.current = false; }}>{open && children}</dialog>;
}

/** Source-type label shown on each candidate so laws, programme guides and counsel answers look different. */
const sourceKind = (type?: string) => (type === '공식 제도안내' ? { key: 'guide', label: '제도안내' }
  : type === '공식 인터넷상담' ? { key: 'counsel', label: '상담' } : { key: 'law', label: '법령' });

export default function App() {
  const workerRef = useRef<Worker | null>(null);
  const questionInput = useRef<HTMLTextAreaElement>(null);
  const [generation, setGeneration] = useState(0);
  const [info, setInfo] = useState<CorpusInfo | null>(null);
  const [query, setQuery] = useState('');
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState('자료 준비 중');
  const [error, setError] = useState('');
  const [cache, setCache] = useState('첫 검색 때 모델 캐시를 확인합니다.');
  const [progress, setProgress] = useState<{ file: string; progress?: number; loaded?: number; total?: number } | null>(null);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [opened, setOpened] = useState<Chunk | null>(null);
  const [copyStatus, setCopyStatus] = useState('');
  const [connection, setConnection] = useState<Connection>(loadConnection);
  const [check, setCheck] = useState<ConnectionCheck>({ state: 'idle' });
  const [runId, setRunId] = useState(0);
  const [feedbackVersion, setFeedbackVersion] = useState(0);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [questionsOpen, setQuestionsOpen] = useState(false);
  const [questionDomain, setQuestionDomain] = useState<QuestionDomain | 'all'>('all');
  const [helpOpen, setHelpOpen] = useState(false);
  const [fontSize, setFontSize] = useState(() => {
    try { const n = Number(localStorage.getItem('labor-rag-font-size')); return [12, 13, 14].includes(n) ? n : 13; }
    catch { return 13; }
  });
  const [use, setUse] = useState<AnswerUse>({ contextIds: [], citedIds: [] });

  useEffect(() => {
    setInfo(null); setError('');
    const worker = new Worker(new URL('./search.worker.ts', import.meta.url), { type: 'module' });
    workerRef.current = worker;
    worker.onmessage = ({ data }) => {
      if (workerRef.current !== worker) return;
      switch (data.type) {
        case 'ready': setInfo(data.value); setStage('검색 준비 완료'); break;
        case 'stage': setStage(data.value); break;
        case 'cache': setCache(data.value); break;
        case 'progress': setProgress(data.value); break;
        case 'result':
          setResult(data.value); setBusy(false); setProgress(null); setStage('검색 완료');
          setUse({ contextIds: [], citedIds: [] });
          setRunId((n) => n + 1);
          window.questionVector = data.value.vector;
          console.info('questionVector', data.value.vector);
          console.info('questionVector JSON', JSON.stringify(data.value.vector));
          break;
        case 'error': setError(data.value); setBusy(false); setProgress(null); setStage('오류 — 아래 안내를 확인하세요'); break;
      }
    };
    worker.onerror = (event) => {
      if (workerRef.current !== worker) return;
      setError(`검색 작업자 오류: ${event.message || '모델/브라우저 호환성을 확인하세요.'}`);
      setBusy(false); setStage('작업자 오류');
    };
    worker.postMessage({ type: 'init', baseUrl: new URL(import.meta.env.BASE_URL, window.location.href).href });
    return () => { worker.terminate(); if (workerRef.current === worker) workerRef.current = null; };
  }, [generation]);

  const search = () => {
    if (!query.trim() || !info || busy) return;
    setBusy(true); setError(''); setProgress(null); setCopyStatus('');
    setStage('검색 요청');
    workerRef.current?.postMessage({ type: 'search', query, requestedDevice: 'webgpu' });
  };
  const cancel = () => {
    workerRef.current?.terminate(); workerRef.current = null;
    setBusy(false); setProgress(null); setStage('검색 취소됨 — 기존 결과 유지');
    setGeneration((g) => g + 1);
  };
  const copyResults = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify({ info, result }, null, 2));
      setCopyStatus('검색 결과를 복사했습니다.');
    } catch { setCopyStatus('클립보드 접근이 제한됐습니다. JSON 다운로드를 이용하세요.'); }
  };
  const browseQuestions = (domain: QuestionDomain | 'all' = 'all') => {
    setQuestionDomain(domain); setQuestionsOpen(true);
  };
  const selectQuestion = (question: string) => {
    if (busy) return;
    setQuery(question); setQuestionsOpen(false);
    requestAnimationFrame(() => questionInput.current?.focus());
  };

  const rows = result?.results ?? [];
  const openedIndex = opened ? rows.findIndex((r) => r.chunk.id === opened.id) : -1;
  void feedbackVersion; // re-render trigger after feedback saves/deletes
  const feedbackCount = feedbackStore.list().length;
  const connState = check.state === 'ok' ? (check.modelFound ? 'ok' : 'warn') : check.state === 'error' ? 'bad' : 'idle';

  return <div className="app-shell" style={{ '--reading-size': `${fontSize}px` } as CSSProperties}>
    <nav className="icon-rail" aria-label="주 메뉴">
      <a href="#main" className="rail-logo" aria-label="노무 길잡이"><img src={counselorLogo} alt="공인노무사 로고" /></a>
      <span className="rail-caption">질문</span>
      {QUESTION_GROUPS.map((g) => <button key={g.id} data-domain={g.id} className={`rail-button domain-menu ${questionsOpen && questionDomain === g.id ? 'active' : ''}`}
        type="button" aria-label={`${g.name} 추천 질문 열기`} aria-haspopup="dialog"
        onClick={() => browseQuestions(g.id)} title={g.description}>
        <DomainIcon domain={g.id} /><span>{g.short}</span>
      </button>)}
      <span className="rail-year">2026</span>
    </nav>
    <header className="topbar">
      <a href="#main" className="brand"><span className="brand-mark">노</span><span>노무 길잡이<small>근거로 답하는 인사·노무 안내</small></span></a>
      <nav className="top-actions" aria-label="설정">
        <label className="font-control">글자
          <select aria-label="글자 크기" value={fontSize} onChange={(e) => {
            const n = Number(e.target.value); setFontSize(n);
            try { localStorage.setItem('labor-rag-font-size', String(n)); } catch { /* optional preference */ }
          }}><option value={12}>작게</option><option value={13}>기본</option><option value={14}>크게</option></select>
        </label>
        <button type="button" className="conn-chip" onClick={() => setSettingsOpen(true)}
          title="답변을 만드는 API 서버를 고르거나 바꿉니다">
          <span className={`dot ${connState}`} aria-hidden="true" />
          <span className="conn-chip-label">답변 모델: {connectionLabel(connection)}</span>
          <span className="conn-chip-action">연결 설정</span>
        </button>
        <button type="button" className="ghost" onClick={() => setFeedbackOpen(true)}>저장된 피드백 <span className="count">{feedbackCount}</span></button>
      </nav>
    </header>

    <main id="main" className="layout">
      <section className="workspace" aria-labelledby="ask-heading">
        <div className="conversation-heading"><div><span className="tiny-label">LABOR GUIDE</span><h1 id="ask-heading">근거와 함께 답하는 노무 상담</h1></div>
          <div className="workspace-actions"><button type="button" className="ghost" disabled={!result} onClick={() => setSourcesOpen(true)}>근거 목록 {result?.results.length ?? 0}</button>
            <button type="button" className="ghost" onClick={() => setHelpOpen(true)}>이용 안내</button></div></div>
        <div className="ask">
          <div className="composer-tools"><button type="button" className="question-shortcut" onClick={() => browseQuestions()} aria-label="추천 질문 모음 열기" aria-haspopup="dialog"><span aria-hidden="true">✦</span>추천 질문 <span>{QUESTION_COUNT}</span></button>
            <span className="topic-legend">{QUESTION_GROUPS.map((g) => <span key={g.id} data-domain={g.id}><i aria-hidden="true" />{g.short}</span>)}</span></div>
          <form className="search-form" onSubmit={(event) => { event.preventDefault(); search(); }}>
            <label htmlFor="question" className="sr-only">인사·노무 질문</label>
            <textarea ref={questionInput} id="question" placeholder="궁금한 노무 내용을 입력하세요. Enter로 전송" value={query}
              onChange={(e) => setQuery(e.target.value)} maxLength={3000} rows={2} disabled={busy}
              onKeyDown={(e) => {
                // IME Enter confirms a Korean syllable, not a request to submit.
                if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
                if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); search(); }
              }} />
            <div className="form-actions">
              <span className="hint">Enter로 질문 · Shift+Enter로 줄바꿈 · 개인정보는 넣지 마세요</span>
              {busy ? <button key="cancel" type="button" className="secondary" onClick={(e) => { e.preventDefault(); cancel(); }}>검색 취소</button>
                : <button key="submit" type="submit" disabled={!info || !query.trim()}>질문하기</button>}
            </div>
          </form>
          <div className="progress-card" role="status" aria-live="polite">
            <div><span className={`indicator ${busy ? 'pulse' : ''}`} /><span>{stage}</span><small>{cache}</small></div>
            {progress?.file && busy && <><small>{progress.file}{Number.isFinite(progress.progress) ? ` · ${progress.progress!.toFixed(0)}%` : ''}</small>
              {Number.isFinite(progress.progress) && <progress max="100" value={progress.progress} aria-label="현재 파일 다운로드 진행률" />}</>}
          </div>
        </div>

        <div className="conversation-scroll" aria-label="질문과 답변">
        {error && <div className="error-banner" role="alert" data-role="search-error"><strong>검색을 완료하지 못했습니다.</strong><p>{error}</p>
          <p>검색 모델은 WebGPU가 필요합니다(최신 Chrome·Edge, 지원 GPU). 이전 검색 결과는 유지됩니다.</p>
          <button type="button" className="secondary" onClick={() => info ? search() : setGeneration((g) => g + 1)}>다시 시도</button></div>}

        {!result && <section className="empty-state" aria-label="이용 방법">
          <div className="welcome-mark" aria-hidden="true"><img src={counselorLogo} alt="" /></div>
          <h2>노무의 질문, 근거부터 찾다.</h2>
          <p className="welcome-sub">공개 법령과 2026년 정부 제도안내 {info?.count ?? '…'}개 자료를 검색해 답변과 출처를 함께 보여드립니다.</p>
          <p className="starter-tip">질문 선택 → 상황에 맞게 수정 → Enter로 질문 · 답변 속 ID를 누르면 원문이 열립니다.</p>
          <QuestionStarters onSelect={selectQuestion} onBrowse={browseQuestions} disabled={busy} />
          <p className="note">첫 검색 때 검색 모델(약 314MB)을 한 번 내려받습니다. 검색은 브라우저 안에서 하고, 답변 단계에서만 질문과 근거를 연결한 API 서버로 보냅니다.</p>
        </section>}

        {result && <>
          <div className="question-message"><span className="message-avatar" aria-hidden="true">나</span><div><span className="message-label">내 질문</span><p className="last-query">{result.query}</p></div></div>
          {result.weakEvidence && <div className="weak-banner" role="note"><strong>근거가 약할 수 있습니다.</strong>
            <p>질문과 가까운 조문을 찾지 못했습니다. 자료 밖의 내용일 수 있으니 답변을 그대로 믿지 마세요.</p></div>}
          <AnswerPanel result={result} runId={runId} connection={connection} corpusDigest={info?.corpusDigest ?? ''}
            store={feedbackStore} onSaved={() => setFeedbackVersion((v) => v + 1)} onOpenChunk={setOpened}
            onOpenSettings={() => setSettingsOpen(true)} onUse={setUse} />
        </>}
        </div>
      </section>

      <aside className={`sidebar ${sourcesOpen ? 'mobile-open' : ''}`} aria-label="근거 자료">
        <div className="sidebar-title"><h2>근거 자료</h2><button type="button" className="sidebar-close ghost" onClick={() => setSourcesOpen(false)}>닫기</button><span className="count">{rows.length || info?.count || '…'}</span></div>
        <div className="sidebar-scroll">
        {result ? <section className="results" aria-labelledby="results-heading">
          <div className="side-head"><h2 id="results-heading">찾은 근거 후보 <span>{rows.length}</span></h2>
            <span className="note">{(result.durationMs / 1000).toFixed(1)}초</span></div>
          <p className="legend"><span className="tag cited">답변 인용</span><span className="tag used">답변에 사용</span> 누르면 원문이 열립니다.</p>
          <ol className="source-list">{rows.map((row, index) => {
            const { law, article } = splitSection(row.chunk.section);
            const cited = use.citedIds.includes(row.chunk.id);
            const used = use.contextIds.includes(row.chunk.id);
            return <li key={row.chunk.id} className={`source-card ${cited ? 'is-cited' : used ? 'is-used' : ''} ${opened?.id === row.chunk.id ? 'is-open' : ''}`}>
              <button type="button" className="source-title" onClick={() => setOpened(row.chunk)}>
                <span className="rank">{index + 1}</span>
                <span className="title-text"><span className="law">{law || row.chunk.source_type}</span>{article}</span>
              </button>
              <div className="source-meta"><span className={`stype stype-${sourceKind(row.chunk.source_type).key}`}>{sourceKind(row.chunk.source_type).label}</span><code>{row.chunk.id}</code>
                {cited ? <span className="tag cited">답변 인용</span> : used ? <span className="tag used">답변에 사용</span> : null}
                {row.chunk.warnings?.length ? <span className="tag warn" title="상세에서 확인">시점 주의</span> : null}
                <a href={row.chunk.url} target="_blank" rel="noopener noreferrer" aria-label={`${row.chunk.id} 공식 원문 (새 창)`}>원문 ↗</a></div>
            </li>;
          })}</ol>
          <details className="side-details"><summary>검색 세부 정보 · 내보내기</summary>
            <p className="note">벡터 상위 10개에 중복 없는 BM25(표기 일치) 후보를 최대 5개 더했습니다. 벡터 1위 코사인 {result.topSimilarity.toFixed(3)} · 경고 기준 {result.threshold}(미보정). 이 수치는 정답 확률이 아닙니다.</p>
            <ul className="score-list">{rows.map((row) => <li key={row.chunk.id}><code>{row.chunk.id}</code>
              <span className={`method ${row.method}`}>{row.method === 'vector' ? '의미' : '표기'}</span>{row.score.toFixed(3)}</li>)}</ul>
            <div className="export-actions"><button type="button" className="text-button" onClick={copyResults}>결과 JSON 복사</button>
              <button type="button" className="text-button" onClick={() => download('retrieval-result.json', { info, result })}>결과 다운로드</button>
              <button type="button" className="text-button" onClick={() => download('question-vector.json', { query: result.query, vector: result.vector, info })}>질문 벡터 JSON</button>
              <span role="status" className="note">{copyStatus}</span></div>
          </details>
        </section> : <section className="guide">
          <h2>다룰 수 있는 질문</h2>
          <ul>{QUESTION_GROUPS.map((g) => <li key={g.id} data-domain={g.id}><i aria-hidden="true" /><strong>{g.name}</strong> {g.description}</li>)}</ul>
          <p className="note">근로기준법과 남녀고용평등법·하위법령, 기간제법, 최저임금법, 퇴직급여법 조문, 고용노동부 상담 1건, 2026년 고용장려금 안내책자 8쪽을 검색합니다.</p>
          <h2>아직 없는 자료</h2>
          <p className="note">2026년 기업지원 안내를 추가했지만 실시간 접수·잔여예산·최신 공고, 고용보험 개인 급여액·일부 별표는 확인하지 않습니다. 자료가 없는 부분은 답변을 보류해야 합니다.</p>
        </section>}
        <p className="legal">답변 모델은 틀릴 수 있습니다. 출처 원문을 직접 확인하세요. 대부분의 조문은 사람이 검토하기 전의 원문 추출본이며, 개별 사건의 법률·노무 판단을 대체하지 않습니다.</p>
        </div>
      </aside>
    </main>
    {sourcesOpen && <button type="button" className="sidebar-backdrop" aria-label="사이드 메뉴 닫기" onClick={() => setSourcesOpen(false)} />}

    <Modal open={!!opened} onClose={() => setOpened(null)} labelledBy="source-dialog-title" className="source-dialog">
      {opened && <><div className="dialog-header"><p className="eyebrow">근거 원문 · {opened.id}{openedIndex >= 0 ? ` · ${openedIndex + 1}/${rows.length}` : ''}</p>
        <div className="dialog-nav">
          {openedIndex >= 0 && <><button type="button" className="secondary" disabled={openedIndex === 0}
            onClick={() => setOpened(rows[openedIndex - 1].chunk)} aria-label="이전 근거">‹ 이전</button>
            <button type="button" className="secondary" disabled={openedIndex === rows.length - 1}
              onClick={() => setOpened(rows[openedIndex + 1].chunk)} aria-label="다음 근거">다음 ›</button></>}
          <button type="button" className="secondary" onClick={() => setOpened(null)}>닫기</button></div></div>
        <h2 id="source-dialog-title">{opened.section}</h2>
        <p className="note">{versionLabel(opened)}{isLaw(opened) ? ' · 조문 자체의 최초 시행일과 다를 수 있음' : ''} · {statusLabel(opened.review_status)}</p>
        {opened.retrieved_at && <p className="note">자료 수집: {opened.retrieved_at.slice(0, 10)}{opened.policy_year ? ` · ${opened.policy_year}년 안내 기준, 현재 접수·지급 가능 여부는 별도 확인` : ''}</p>}
        {opened.warnings?.map((warning) => <p className="weak-banner" key={warning}>{warning}</p>)}
        <pre className="full-source">{sourceBody(opened)}</pre><a href={opened.url} target="_blank" rel="noopener noreferrer">공식 원문 열기 ↗</a></>}
    </Modal>

    <Modal open={questionsOpen} onClose={() => setQuestionsOpen(false)} labelledBy="questions-heading" className="questions-dialog">
      <QuestionLibrary selected={questionDomain} onSelectGroup={setQuestionDomain} onSelect={selectQuestion}
        onClose={() => setQuestionsOpen(false)} disabled={busy} />
    </Modal>

    <Modal open={settingsOpen} onClose={() => setSettingsOpen(false)} labelledBy="connection-heading" className="settings-dialog">
      <ConnectionPanel value={connection} onChange={setConnection} check={check} onCheck={setCheck} onClose={() => setSettingsOpen(false)} />
    </Modal>

    <Modal open={feedbackOpen} onClose={() => setFeedbackOpen(false)} labelledBy="feedback-heading" className="feedback-dialog">
      <FeedbackPanel store={feedbackStore} version={feedbackVersion} onChange={() => setFeedbackVersion((v) => v + 1)} onClose={() => setFeedbackOpen(false)} />
    </Modal>
    <Modal open={helpOpen} onClose={() => setHelpOpen(false)} labelledBy="help-heading" className="help-dialog">
      <div className="dialog-header"><h2 id="help-heading">노무 길잡이 이용 안내</h2><button type="button" className="secondary" onClick={() => setHelpOpen(false)}>닫기</button></div>
      <div className="help-grid">
        <section><h3>질문하기</h3><p>아래 입력창에 상황을 적고 Enter로 보내세요. Shift+Enter로 줄을 바꿀 수 있습니다. 한글 입력 중 Enter는 글자 조합만 완료합니다.</p><p>첫 검색은 약 314MB 모델을 내려받습니다. 최신 Chrome·Edge와 WebGPU 지원 기기가 필요합니다.</p></section>
        <section><h3>질문과 출처 찾기</h3><p>왼쪽 아이콘이나 입력창 위 「추천 질문」을 누르면 팝업이 열립니다. 여섯 분야(근로계약·임금·휴가·괴롭힘·모성보호·정부지원)의 질문을 고르면 입력창에 채워지고 팝업이 닫힙니다. ✕ 버튼, Esc, 팝업 바깥 클릭으로도 닫을 수 있습니다. 근거는 왼쪽 「근거 자료」나 답변 속 ID로 엽니다.</p><p>검색은 브라우저에서, 답변 생성은 연결한 API 서버에서 이루어집니다.</p></section>
        <section><h3>주의할 점</h3><p>답변과 자동 점수는 법률적 정확성을 보장하지 않습니다. 실제 직원의 개인정보는 입력하지 마세요.</p><p>기업지원은 2026년 공식 안내책자 기준입니다. 신청 전에 최신 공고·예산·개별 자격을 재확인하세요. 고용보험 개인 급여액과 일부 별표는 아직 없습니다.</p></section>
      </div>
    </Modal>
  </div>;
}
