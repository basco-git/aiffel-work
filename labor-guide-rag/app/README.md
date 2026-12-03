# 검색 개발 버전

이번 앱은 초기 15개 청크를 대상으로 **실제 임베딩 → 코사인 + BM25 검색 → 근거·출처 확인**을 점검합니다. 답변 생성·Judge·Reranker·사람 피드백 기능은 다음 단계이며, 초기 코퍼스가 A 영역 전체를 포괄한다고 표현하지 않습니다.

## 준비·실행

Node 22.12 이상 권장. 프로젝트의 `app/` 폴더에서 실행합니다. PowerShell 실행 정책에 막히지 않도록 `npm.cmd`를 사용합니다.

```powershell
npm.cmd ci
node embed-docs-browser-path.mjs
npm.cmd run dev
```

개발 주소: `http://127.0.0.1:5173/`. 종료된 경우 다시 실행해야 합니다. 이 단계에서는 원격 생성 API 주소·키가 필요하지 않습니다.

## 임베딩과 검색 점검

```powershell
npm.cmd test
node check-retrieval.mjs --hybrid
npm.cmd run build
npm.cmd run test:browser
```

- `embed-docs-browser-path.mjs`: Node CPU에서 문서를 1개씩 임베딩합니다. 설정·코퍼스 해시와 결과를 함께 기록합니다.
- `public/moducon-docs.json`: 원본 필드와 768차원 벡터를 보존한 정적 벡터스토어.
- `public/vectorstore-meta.json`: 생성 시각·설정/코퍼스 해시. 원문이나 모델이 달라지면 재임베딩해야 하며 앱은 불일치를 오류로 표시합니다.
- `check-retrieval.mjs`: 질문별 상위 10개와 11위를 출력합니다. `--hybrid`는 BM25 추가 후보까지 출력합니다. 질문을 인자로 넘기면 기본 예시를 대체합니다.
- Node 모델 캐시는 `app/.cache/models/`에 두며 git에 올리지 않습니다. 네트워크 제약으로 Node 다운로드가 어려울 때 프로젝트 루트에서 `python scripts/prefetch_embedding.py`로 동일 고정 리비전의 공식 파일을 캐시에 미리 받을 수 있습니다. 다른 가중치나 임의 벡터로 대체하는 기능이 아닙니다.
- 기본 검색은 벡터10개 + 중복 없는 양수 BM25최대5개. BM25는 본문만, 한 글자·불용어 제외, 부분 토큰 일치로 점수화합니다. BM25 후보가 없으면 벡터로 보충하지 않습니다.
- BM25 정규화는 추가 후보 내 최고점 기준입니다. 코사인 점수와 같은 척도가 아닙니다.
- `0.55`는 벡터1위의 미보정 초기 경고값입니다. 검색 후보가 나온다는 사실만으로 답변할 근거가 있는 것은 아닙니다.

### Node·브라우저 동일 문구 비교

1. 앱에서 질문하고 ‘질문 벡터 JSON’을 내려받습니다. 다운로드에는 질문과 벡터가 포함되므로 개인정보가 없는 질문만 사용합니다.
2. 임시로 `app/public/question-vector.json`에 둡니다. git에서 제외되어 있지만 개발 서버에서 접근 가능하므로 민감한 정보를 넣지 않습니다.
3. 앱에 보낸 정확한 문구로 아래 명령을 실행합니다.

```powershell
node check-retrieval.mjs --compare "연차휴가는 몇 년 근속하면 가산되나요?"
```

4. 코사인 >= 0.99를 확인하고 임시 파일을 제거합니다. 비교 전에 모델 리비전·양자화·토크나이저·역할별 접두어가 같은지 확인합니다.

개발자 콘솔에는 `window.questionVector`와 JSON 문자열도 출력합니다. 질문과 검색 기록은 기본적으로 저장·전송하지 않으며 사용자가 내보내기를 선택한 경우에만 파일을 생성합니다.

## PC 부담·캐시·취소

- 추론은 Web Worker에서 실행하여 화면과 분리합니다. Node는 세션2스레드로 제한합니다. 브라우저는 **WebGPU가 필수**입니다(이 모델의 양자화 가중치는 WASM에서 실행되지 않음, `../EMBEDDING.md` 참조).
- 첫 검색에서 텍스트 모델과 토크나이저·런타임을 내려받습니다. 이미지·음성 인코더를 로드하지 않습니다.
- 텍스트 모델 가중치는 q8 약314MB이며 토크나이저·런타임을 포함한 전체 다운로드·메모리 요구량이 아닙니다.
- 모델 파일별 진행률과 Cache API에서 확인한 저장 상태를 표시합니다. 브라우저 설정·저장공간 정책에 따라 캐시가 지워지거나 사용할 수 없을 수 있습니다.
- ‘검색 취소’는 작업자를 종료해 모델 로딩/추론을 중단합니다. 이전 검색 결과는 지우지 않으며 다음 검색은 작업자를 새로 준비합니다.
- WebGPU를 지원하지 않는 브라우저에서는 이유를 설명하는 오류를 표시하며 검색하지 못합니다. WASM·다른 양자화로 몰래 대체하지 않습니다. 최신 Chrome·Edge와 지원 GPU가 필요합니다.

## 테스트·기록

- Node 단위 테스트: 검색 조합·BM25 추가·중복·경고·벡터 형식·URL·설정 변경 감지.
- 브라우저 테스트: 설치된 Chrome의 분리된 자동화 컨텍스트 사용. 실제 WebGPU 추론·원문 링크·근거 상세·캐시 재방문·모바일 넘침 점검, 잘못된 메타데이터·다운로드 취소는 별도 오류 주입 시험.
- 브라우저 테스트는 첫 실행에 모델 다운로드 시간이 필요합니다. `reports/`에 실행 수치, `test-results/`에 디버그 화면을 저장합니다. 후자는 git 제외입니다.
- 아직 수행하지 않은 시험이나 측정치를 성공으로 간주하지 않습니다. 실제 결과와 제약은 프로젝트 상위 README에 기록합니다.

## 화면 구성

- 질문은 **Enter로 전송**, **Shift+Enter로 줄바꿈**합니다. 한글 IME 조합 중 Enter와 키코드229는 전송으로 처리하지 않습니다.

- **맨 왼쪽 아이콘 줄:** 공인노무사 로고(제공된 `../imge/` 아이콘, 흰색 표시)와 분야 메뉴 6개(근로계약·임금·휴가·괴롭힘·모성보호·지원)입니다. 누르면 가운데에 추천 질문 팝업이 열립니다(✕ 버튼·Esc·바깥 클릭으로 닫힘, 질문을 고르면 입력창에 채워지고 자동으로 닫힘). 왼쪽 패널은 근거 자료만 보여 줍니다. 분야마다 색을 달리하고 배경 그라데이션·카드 등장 효과를 넣어 화면을 덜 단조롭게 했습니다(움직임 줄이기 설정을 따름). 근거 목록·이용 안내·설정은 위쪽 바와 본문에 이미 있어 아이콘 줄에서 뺐습니다.
- **추천 질문(35개, 6개 분야):** 근로계약 5·임금 5·휴가·근로시간 5·직장 내 괴롭힘 5·모성보호 7·정부지원 8. 처음에는 "광범위한 근로조건(A) 하나"였던 것을 직장인이 실제로 궁금해하는 주제로 나눴습니다. 첫 화면에 분야마다 2개씩 같은 수로 보이고 「질문 모두 보기」로 전체를 엽니다. 답변이 나온 뒤에도 입력창 위 「추천 질문 35」 버튼이나 아이콘 줄로 다시 열 수 있습니다(`src/questions.ts`). 모든 질문은 수집한 자료에 근거가 있는 것만 넣었습니다. 질문만 들어 있고 정해진 답은 없습니다. 고르면 입력창에 채워지고 직접 고쳐 보낼 수 있습니다. C 질문은 "2026년 안내 기준"을 질문에 포함하고 패널에 "신청 전 최신 공고 재확인" 안내를 붙입니다.
- **위쪽 바:** 지금 연결된 답변 모델과 「연결 설정」 버튼, 「저장된 피드백 N」 버튼만 둡니다. API 설정과 저장된 피드백은 팝업으로 열립니다.
- **본문:** 참고 이미지 기반의 차콜·청록색 채팅 화면입니다. 질문·답변은 가운데 스크롤 영역에, 질문 입력은 항상 아래쪽에 둡니다. 입력·답변은 기본 13px이고 위쪽 「글자 크기」에서 12/13/14px로 바꿀 수 있습니다(이 브라우저에 선택 저장). 답변의 제목·목록·굵은 글씨는 읽기 쉽게 표시하고, HTML은 넣지 않습니다. 답변 평가 양식은 「이 답변 평가하기」 안에 접혀 있습니다.
- **왼쪽 패널(스크롤해도 따라옴):** 분야 메뉴나 추천 질문 버튼을 누르면 추천 질문, 검색이 끝나면 근거 후보 목록으로 바뀝니다(본문 위쪽 「근거 목록」 버튼으로 다시 열 수 있음). 목록은 순위·법령·조문 제목만 보이고, **답변 인용**(답변이 [ID]로 가리킨 근거)·**답변에 사용**(프롬프트에 넣은 근거)·**시점 주의** 표시를 붙입니다. 누르면 원문 팝업이 열리고 팝업에서 이전/다음 근거로 넘어갈 수 있습니다. 유사도 수치와 JSON 내보내기는 「검색 세부 정보」 안에 둡니다.
- 모바일(760px 이하)에서는 근거 목록을 왼쪽 § 버튼으로 여는 서랍에 둡니다. 질문 입력창은 화면 아래에 남고, 답변 영역만 스크롤됩니다. 이용 방법은 ? 버튼 또는 「이용 안내」 팝업에서 볼 수 있습니다.
- **서버 구분:** 퍼실리테이터 기본 주소는 `https://gaming-finlike-directive.ngrok-free.dev/v1`입니다. `battery-refusal-riches.ngrok-free.dev`는 사용자의 개인 Colab 주소이며 퍼실리테이터 주소가 아닙니다. 브라우저에 이미 저장한 개인 주소는 덮어쓰지 않고 「개인 Colab」·직접 입력으로 구분합니다. 「연결 설정」에서 퍼실리테이터를 고르면 올바른 기본 주소로 바뀝니다.

## 답변 생성·자동 판정·사람 피드백

### A+B 확장 평가

기존 A118개에 B62개를 추가해 총180개입니다. 남녀고용평등법·하위법령 및 여성 보호 관련 조문을 검색합니다. 기업 지원사업·고용보험 급여액·일부 별표는 미수집입니다. 과거 `answer-eval.json`의 Q10 거절 기대값은 A 전용 코퍼스 당시 기준이므로 B 검증에는 아래 별도 세트를 사용합니다.

```powershell
node eval-retrieval.mjs --set eval/ab-eval.json --report reports/ab-retrieval-eval.json
node run-answer-eval.mjs --set eval/ab-eval.json --out-dir reports/ab-experiments --base https://gaming-finlike-directive.ngrok-free.dev/v1 --model cyankiwi/Qwen3.5-4B-AWQ-4bit --key local --temperature 0 --max-tokens 1500 --calc --label ab-qwen-k8
```

새 결과는 `reports/ab-experiments/`에 따로 저장하므로, 과거 A 전용 결과 비교표와 섞이지 않습니다.

- 「연결 방식」에서 고릅니다. **퍼실리테이터 서버(Qwen 4B)**: 기본값, 키 불필요(Colab이 꺼지면 연결 안 됨). **Gemini(본인 API 키)**: [Google AI Studio](https://aistudio.google.com/apikey)에서 발급한 키를 넣으면 `gemini-3.5-flash-lite`로 답변·판정합니다(평가에서 품질이 가장 좋았음, 무료 등급은 입력이 Google 서비스 개선에 쓰일 수 있음). **직접 입력**: 다른 OpenAI 호환 서버. 방식을 바꾸면 주소·모델이 채워지고 키는 지워집니다.
- ngrok 안내 페이지를 건너뛰는 헤더는 ngrok 주소에만 보냅니다(Gemini는 이 헤더가 있으면 브라우저 사전 요청을 403으로 거부함).
- 위쪽 「연결 설정」 팝업에 OpenAI 호환 주소(`/v1`까지)·키·모델명을 넣습니다(근거 개수·빠른 답변은 「고급 설정」). 주소·모델명·근거 개수만 이 브라우저에 저장하고 **키는 저장하지 않습니다**(새로고침하면 다시 입력). 원격 주소는 https만, http는 localhost만 허용합니다.
- 「질문하기」: 브라우저에서 검색 → 앞쪽 근거 N개(기본 8)를 `[ID | section | URL] 본문` 형식으로 프롬프트에 넣어 스트리밍 답변 → 같은 서버·모델로 자동 판정.
- 답변 속 `[ID]`는 근거 상세 버튼이 되고, 프롬프트에 없던 ID는 `ID?`로 표시합니다. 출처 확인·자동 판정·사람 피드백은 서로 다른 칸에 둡니다.
- 답변 요청은 항상 `temperature: 0`, `max_tokens: 1500`을 보냅니다(실험 1에서 반복 폭주·외국 문자 섞임이 사라짐). 「빠른 답변」은 `chat_template_kwargs.enable_thinking=false`를 추가로 보냅니다. 서버가 400으로 거부하면 먼저 `chat_template_kwargs`만 빼고, 그래도 거부하면 추가 옵션을 모두 빼고 재시도하며 뺀 옵션을 화면에 표시합니다.
- 계산 질문(근속 연차, 1년 미만 연차, 연장·야간·휴일 가산임금, 퇴직금 최저액)은 `shared/calc.mjs`가 질문의 숫자로 계산해 화면의 「앱 계산기 결과」 칸에 계산식·전제와 함께 보이고, 같은 값을 `[앱 계산 결과]`로 프롬프트에 넣어 모델은 설명만 합니다. 필요한 숫자가 없으면 계산하지 않습니다. 판정도 `response_format` → `chat_template_kwargs` 순서로 빼며 재시도합니다.
- 사람 피드백은 동의한 경우에만 이 브라우저 localStorage에 저장되고, 표에서 자동 판정과 나란히 보이며 JSON으로 내보내거나 지울 수 있습니다. 다른 기기의 피드백과 자동으로 합쳐지지 않습니다.

### 고정 질문 실험 (실제 서버 필요)

```powershell
node run-answer-eval.mjs --base https://<서버>/v1 --model <모델명> --key local --label baseline
node run-answer-eval.mjs --base https://<서버>/v1 --model <모델명> --key local --temperature 0 --max-tokens 1500 --calc --label exp2
node compare-experiments.mjs baseline exp1 exp2   # 자동 지표 표 → reports/experiment-comparison.md

# Gemini(OpenAI 호환). 키는 사용자 환경변수 GEMINI_API_KEY에서 읽음
$env:GEMINI_API_KEY = [Environment]::GetEnvironmentVariable('GEMINI_API_KEY','User')
node run-answer-eval.mjs --base https://generativelanguage.googleapis.com/v1beta/openai --model gemini-3.5-flash-lite --key-env GEMINI_API_KEY --temperature 0 --max-tokens 1500 --calc --pause-ms 4000 --label exp3
# 기존 답변은 그대로 두고 판정 모델만 바꿔 다시 채점
node rejudge.mjs exp2-temp0-max1500-calc --base https://generativelanguage.googleapis.com/v1beta/openai --model gemini-3.5-flash-lite --key-env GEMINI_API_KEY --pause-ms 4000
```

판정을 다른 서버·모델로 하려면 `--judge-base`, `--judge-model`, `--judge-key-env`를 씁니다. 429·503은 15초씩 늘려 최대 4번 다시 시도합니다.

`eval/answer-eval.json`의 Q01~Q14(사용자 질문 Q01~Q10 포함, 계산 문항은 기대값 정규식 포함)를 앱과 같은 검색·프롬프트·판정으로 실행하고 `reports/experiments/`에 저장합니다. 변수: `--k`(근거 개수), `--no-bm25`, `--no-fast`, `--temperature`, `--max-tokens`, `--calc`(계산기), `--only Q05,Q06`. 스크립트는 지정하지 않은 옵션을 보내지 않으므로, 앱과 같은 조건은 `--temperature 0 --max-tokens 1500 --calc`입니다. 키는 `--key`나 `LLM_API_KEY` 환경 변수로만 받고 파일에 쓰지 않습니다. 자동 값만 내므로 루브릭 수동 채점은 따로 기록합니다.

### 검증 범위

`tests/calc.test.mjs`(8개)는 계산기 규칙과 사용자 계산 질문 5개의 기대값을 확인합니다. `tests/generation.test.mjs`와 `browser-tests/answer.spec.ts`는 **모의 API**로 스트리밍·인용 처리·오류 분류·중지·판정 검증·피드백 저장을 확인합니다. 실제 모델의 답변 품질·거절 동작은 이것으로 검증되지 않습니다.

## 배포 관련

상대 `base`와 `import.meta.env.BASE_URL`로 정적 파일을 불러옵니다. 향후 기존 GitHub Pages 배포를 덮어쓰지 않도록 워크플로 통합 후 배포해야 합니다. 로컬 개발 주소를 실제 제출용 배포 URL로 사용하지 않습니다.
