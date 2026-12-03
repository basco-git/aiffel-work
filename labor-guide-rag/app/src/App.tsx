import { useEffect, useRef, useState } from 'react';
import type { Chunk, CorpusInfo, SearchResult } from './types';
import ConnectionPanel, { loadConnection, type Connection, type ConnectionCheck } from './ConnectionPanel';
import AnswerPanel from './AnswerPanel';
import FeedbackPanel from './FeedbackPanel';
import { feedbackStore } from './feedbackStore';

declare global { interface Window { questionVector?: number[] } }
const examples = [
  '연차휴가는 몇 년 근속하면 가산되나요?',
  '상여금을 줄이는 취업규칙 변경은 근로자 동의가 필요한가요?',
  '근로계약서에는 어떤 내용을 서면으로 적어야 하나요?',
];
const isLaw = (chunk: Chunk) => (chunk.source_type ?? '법령') === '법령';
const versionLabel = (chunk: Chunk) => isLaw(chunk)
  ? `법령 버전 시행일 ${dateLabel(chunk.version_effective_date)}`
  : `${chunk.source_type} · ${chunk.version_effective_date}`;
const statusLabel = (status: string) => status === 'source_checked_pending_domain_review'
  ? '원문 대조 완료 · 전문가 검토 전'
  : status === 'verbatim_extract_unreviewed' ? '원문 기계 추출 · 사람 검토 전' : status;
const dateLabel = (value: string) => /^\d{8}$/.test(value)
  ? `${value.slice(0, 4)}.${value.slice(4, 6)}.${value.slice(6, 8)}` : value;

function download(name: string, value: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }));
  const link = document.createElement('a'); link.href = url; link.download = name; link.click();
  URL.revokeObjectURL(url);
}

export default function App() {
  const workerRef = useRef<Worker | null>(null);
  const [generation, setGeneration] = useState(0);
  const [info, setInfo] = useState<CorpusInfo | null>(null);
  const [query, setQuery] = useState('');
  const [device, setDevice] = useState('webgpu');
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState('자료 준비 중');
  const [error, setError] = useState('');
  const [cache, setCache] = useState('첫 검색 시 모델 캐시를 확인합니다.');
  const [progress, setProgress] = useState<{ file: string; progress?: number; loaded?: number; total?: number } | null>(null);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [opened, setOpened] = useState<Chunk | null>(null);
  const [copyStatus, setCopyStatus] = useState('');
  const modal = useRef<HTMLDialogElement>(null);
  const [connection, setConnection] = useState<Connection>(loadConnection);
  const [check, setCheck] = useState<ConnectionCheck>({ state: 'idle' });
  const [runId, setRunId] = useState(0);
  const [feedbackVersion, setFeedbackVersion] = useState(0);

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

  useEffect(() => {
    if (opened) modal.current?.showModal();
    else modal.current?.close();
  }, [opened]);

  const search = () => {
    if (!query.trim() || !info || busy) return;
    setBusy(true); setError(''); setProgress(null); setCopyStatus('');
    setStage('검색 요청');
    workerRef.current?.postMessage({ type: 'search', query, requestedDevice: device });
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

  return <>
    <header className="topbar"><a href="#main" className="brand"><span className="brand-mark">노</span>노무 길잡이</a>
      <span className="build-tag">MAIN QUEST 3 · RAG 개발 버전</span></header>
    <main id="main" className="layout">
      <aside className="sidebar">
        <p className="eyebrow">PUBLIC EVIDENCE / KOREA</p>
        <h1>노무의 질문,<br />근거부터 찾다.</h1>
        <p className="intro">인사·노무 담당자와 사업주를 위한<br />근로기준법 중심 공개 자료 검색</p>
        <div className="scope-card"><h2>현재 확인할 수 있는 것</h2>
          <p>질문의 의미와 같은 표기를 함께 찾아, 관련 조문과 출처를 공개합니다.</p>
          <ul><li>근로계약·기간제</li><li>임금·근로시간</li><li>연차휴가·취업규칙</li></ul>
          <span className="note">현재 {info?.count ?? '…'}개 청크(근로기준법·시행령·시행규칙·기간제법·최저임금법·퇴직급여법 조문과 공식 상담 1건)를 검색합니다.<br />대부분 사람이 읽고 검토하기 전의 원문 추출본입니다. 출산·육아·지원정책 자료는 아직 없습니다.</span>
        </div>
        <div className="roadmap"><span className="current">01 근거 검색</span><span className="current">02 답변·출처·Judge·피드백</span><span>03 재순위 비교·배포</span></div>
        <p className="legal">답변은 검색된 공개 자료만 근거로 생성하도록 지시하지만, 생성 모델은 틀릴 수 있습니다. 출처 원문을 직접 확인하세요. 검색 점수·자동 판정 점수는 법률적 정확성이나 적용 가능성을 보장하지 않습니다.</p>
      </aside>
      <section className="workspace" aria-labelledby="search-heading">
        <div className="section-head"><div><p className="eyebrow">HYBRID RETRIEVAL</p><h2 id="search-heading">어떤 근거가 필요한가요?</h2></div>
          <span className={`status-pill ${busy ? 'working' : ''}`}>{busy ? '처리 중' : info ? '자료 준비됨' : '자료 확인 중'}</span></div>
        <ConnectionPanel value={connection} onChange={setConnection} check={check} onCheck={setCheck} />
        <form className="search-form" onSubmit={(event) => { event.preventDefault(); search(); }}>
          <label htmlFor="question">인사·노무 질문</label>
          <textarea id="question" placeholder="예: 근로계약서에 꼭 적어야 할 내용은 무엇인가요?" value={query}
            onChange={(e) => setQuery(e.target.value)} maxLength={3000} rows={3} disabled={busy} />
          <div className="form-actions"><label className="device-label">실행 환경
            <select aria-label="임베딩 실행 환경" value={device} onChange={(e) => setDevice(e.target.value)} disabled={busy}>
              <option value="webgpu">WebGPU · 필수 (이 모델은 WASM 미지원)</option>
            </select></label>
            {busy ? <button key="cancel" type="button" className="secondary" onClick={(e) => { e.preventDefault(); cancel(); }}>검색 취소</button>
              : <button key="submit" type="submit" disabled={!info || !query.trim()}>질문하기 <span aria-hidden="true">↗</span></button>}</div>
        </form>
        <div className="examples" aria-label="질문 예시">{examples.map((example, i) => <button type="button" key={example}
          disabled={busy} onClick={() => setQuery(example)} title={example}>{['연차 가산', '취업규칙 변경', '근로계약서'][i]} <span aria-hidden="true">＋</span></button>)}</div>
        <div className="download-note"><strong>첫 검색 안내</strong> 텍스트 모델 가중치 약 314MB(q8)와 토크나이저·실행 파일을 받습니다.
          검색(질문 임베딩)은 브라우저 안에서 실행합니다. 답변·판정 단계에서는 질문과 검색된 근거를 위에 입력한 API 서버로 보냅니다. 캐시·최대 메모리·실제 시간은 기기 환경에 따라 다릅니다.</div>
        <div className="progress-card" role="status" aria-live="polite"><div><span className={`indicator ${busy ? 'pulse' : ''}`} />{stage}</div>
          {progress?.file && busy && <><small>{progress.file}{Number.isFinite(progress.progress) ? ` · ${progress.progress!.toFixed(0)}%` : ''}</small>
            {Number.isFinite(progress.progress) && <progress max="100" value={progress.progress} aria-label="현재 파일 다운로드 진행률" />}</>}
          <small>{cache}</small></div>
        {error && <div className="error-banner" role="alert" data-role="search-error"><strong>검색을 완료하지 못했습니다.</strong><p>{error}</p>
          <p>이 앱의 임베딩 모델은 WebGPU가 필요합니다(최신 Chrome·Edge, 지원 GPU). 이전 검색 결과는 유지됩니다.</p>
          <button type="button" className="secondary" onClick={() => info ? search() : setGeneration((g) => g + 1)}>다시 시도</button></div>}
        {!result && <section className="empty-state"><span aria-hidden="true">§</span><h3>답변보다 먼저, 출처를 확인하세요.</h3>
          <p>질문하면 벡터 상위 10개에 중복 없는 BM25 후보를 최대 5개 더해 찾고,<br />그 가운데 앞쪽 근거만으로 답변을 생성한 뒤 자동 판정합니다.</p>
          <p className="note">자료 밖 질문에도 후보는 나올 수 있습니다.<br />후보가 있다는 사실이 답의 근거가 있다는 뜻은 아닙니다.</p></section>}
        {result && <section className="results" aria-labelledby="results-heading">
          <div className="result-head"><div><p className="eyebrow">RETRIEVED SOURCES</p><h2 id="results-heading">찾은 근거 후보 <span>{result.results.length}</span></h2></div>
            <span className="note">{(result.durationMs / 1000).toFixed(1)}초 · {result.device}</span></div>
          <p className="last-query">검색한 질문: {result.query}</p>
          <div className={result.weakEvidence ? 'weak-banner' : 'evidence-note'} role="note">
            <strong>{result.weakEvidence ? '근거가 약할 수 있습니다.' : '검색 후보를 원문과 대조하세요.'}</strong>
            <span> 벡터 1위 코사인 {result.topSimilarity.toFixed(3)} · 경고 초기값 {result.threshold} (미보정).</span>
            <p>이 수치는 정답 확률이 아닙니다. 시행일·적용 대상·예외를 별도로 확인해야 합니다.</p></div>
          <AnswerPanel result={result} runId={runId} connection={connection} corpusDigest={info?.corpusDigest ?? ''}
            store={feedbackStore} onSaved={() => setFeedbackVersion((v) => v + 1)} onOpenChunk={setOpened} />
          <h3 className="candidates-heading">검색된 근거 후보 전체</h3>
          <div className="export-actions"><button type="button" className="text-button" onClick={copyResults}>결과 JSON 복사</button>
            <button type="button" className="text-button" onClick={() => download('retrieval-result.json', { info, result })}>결과 다운로드</button>
            <button type="button" className="text-button" onClick={() => download('question-vector.json', { query: result.query, vector: result.vector, info })}>질문 벡터 JSON</button>
            <span role="status" className="note">{copyStatus}</span></div>
          <ol className="source-list">{result.results.map((row, index) => <li key={row.chunk.id} className="source-card">
            <div className="source-meta"><span className="rank">{String(index + 1).padStart(2, '0')}</span>
              <span className={`method ${row.method}`}>{row.method === 'vector' ? '의미 · VECTOR' : '표기 · BM25'}</span><code>{row.chunk.id}</code>
              <span className="score">{row.method === 'vector' ? '코사인' : 'BM25 정규화'} {row.score.toFixed(3)}</span></div>
            <h3><button type="button" className="source-title" onClick={() => setOpened(row.chunk)}>{row.chunk.section}</button></h3>
            <p className="excerpt">{row.chunk.text.slice(0, 220)}{row.chunk.text.length > 220 ? '…' : ''}</p>
            {row.chunk.warnings?.length ? <p className="source-warning">유효기간 주의사항 포함 — 상세에서 확인</p> : null}
            <div className="source-footer"><span>{versionLabel(row.chunk)} · {statusLabel(row.chunk.review_status)}</span>
              <button type="button" className="text-button" onClick={() => setOpened(row.chunk)}>근거 상세</button>
              <a href={row.chunk.url} target="_blank" rel="noopener noreferrer">공식 원문 ↗</a></div>
          </li>)}</ol>
          <p className="note">BM25 정규화 점수와 코사인 유사도는 서로 다른 척도입니다. 숫자만으로 비교하지 마세요.</p>
        </section>}
        <FeedbackPanel store={feedbackStore} version={feedbackVersion} onChange={() => setFeedbackVersion((v) => v + 1)} />
      </section>
    </main>
    <footer className="page-footer">노무 길잡이 · 공개 자료 기반 정보 안내 도구 · 개별 사건의 전문적인 법률·노무 판단을 대체하지 않습니다.</footer>
    <dialog ref={modal} onClose={() => setOpened(null)} onCancel={() => setOpened(null)} aria-labelledby="source-dialog-title">
      {opened && <><div className="dialog-header"><p className="eyebrow">SOURCE DETAIL · {opened.id}</p>
        <button type="button" className="secondary" onClick={() => setOpened(null)}>닫기</button></div>
        <h2 id="source-dialog-title">{opened.section}</h2><p className="note">{versionLabel(opened)}{isLaw(opened) ? ' · 조문 자체의 최초 시행일과 다를 수 있음' : ''}</p>
        <p className="note">검토 상태: {statusLabel(opened.review_status)} · 전문가 검토·답변 품질 보증 아님</p>
        {opened.warnings?.map((warning) => <p className="weak-banner" key={warning}>{warning}</p>)}
        <pre className="full-source">{opened.text}</pre><a href={opened.url} target="_blank" rel="noopener noreferrer">공식 원문 열기 ↗</a></>}
    </dialog>
  </>;
}
