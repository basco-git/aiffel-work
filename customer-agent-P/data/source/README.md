# HR Q&A 합성 데이터셋 초안 (한국어)

HR 담당자에게 자주 접수되는 질문 248개를 12개 카테고리로 정리하고, 질문 변형·상황 맥락·말투를 더해 **2,232개 Q&A 쌍**으로 확장한 챗봇 학습·평가용 초안 데이터셋입니다. 각 레코드에는 페르소나, 민감도, 담당자 확인 필요 여부, 법령 근거 태그, 기준일이 포함됩니다.

- 버전: `0.1.0-draft`
- 기준일: `2026-12-23`
- 상태: `draft_requires_legal_review` (전 행 `requires_legal_review: true`)
- 규모: 시드 248개 / Q&A 쌍 2,232개 (시드당 9개 변형)
- 분할: train 2,007쌍 / eval 225쌍 (eval 시드 25개, 10.08%)

> ## ⚠️ 먼저 읽어 주세요
> - 이 데이터는 **법률 자문이 아닌 초안**입니다. 공개 FAQ의 주제와 일반 노동법 원칙을 참고해 AI가 새로 작성한 합성 데이터이며, 원문 FAQ를 복제하지 않았습니다.
> - 모든 레코드에 `requires_legal_review: true`가 붙어 있습니다. **실제 학습·배포 전에 노무사·변호사 등 전문가의 법령·조문·수치 검수와 최신 법령 대조가 필요합니다.**
> - 법령·제도·수치(최저임금, 보험료율, 휴가 일수, 각종 기한 등)는 이후 개정될 수 있습니다. 개별 사안의 결론은 회사 취업규칙·근로계약·사실관계에 따라 달라질 수 있으므로, 답변은 확정적 판단이 아닌 일반 안내로만 활용해야 합니다.
> - `last_verified: "2026-12-23"`은 **작성 기준일**이며, 전체 조문의 최신성·정확성을 검증했다는 뜻이 아닙니다.

## 1. 빠른 요약

| 항목 | 값 |
|---|---|
| 시드 질문 | 248개 |
| 카테고리 | 12개 |
| 시드당 변형 | 9개 |
| 전체 Q&A 쌍 | 2,232개 |
| 고유 생성 질문 | 2,232개 (중복 0) |
| train / eval 쌍 | 2,007 / 225 |
| eval 시드 | 25개 (전체 시드의 10.08%) |
| 법령 근거 태그 보유 시드 | 210개 |
| 법령 근거 미표기 시드 | 38개 (`reports/stats.md` 참고) |
| `requires_human=true` 쌍 | 1,125개 |
| `needs_company_policy=true` 쌍 | 1,899개 |
| 평균 길이(문자) | 질문 56.6 / `answer_short` 111.6 / `answer_long` 322.4 |

## 2. 폴더 구조

```
hr-qa-dataset/
├─ README.md
├─ data/
│  ├─ hr-qa-draft.jsonl            # 2,232행 플랫 Q&A + 메타데이터
│  ├─ hr-qa-chatml.jsonl           # 2,232행 ChatML 포맷
│  ├─ hr-qa-chatml.train.jsonl     # 2,007행 (split=train)
│  ├─ hr-qa-chatml.eval.jsonl      # 225행 (split=eval)
│  ├─ hr-qa-seeds.json             # 통합 시드 248건
│  └─ dataset_card.json            # 데이터셋 메타·면책
├─ reports/
│  ├─ stats.json                   # 카테고리·스타일·법령 통계
│  ├─ stats.md                     # 통계 요약(표)
│  └─ validation_report.json       # 독립 검증 결과
└─ src/
   ├─ build_dataset.py             # 데이터셋 생성 스크립트
   ├─ validate_dataset.py          # 검증 스크립트
   └─ seeds/
      ├─ 01-pay.json               # PAY-01~24 (no 1~24)
      ├─ 02-leave.json             # LEAVE-01~30 (no 25~54)
      ├─ 03-time.json              # TIME-01~20 (no 55~74)
      ├─ 04-benefits.json          # BEN-01~20 (no 75~94)
      ├─ 05-onboarding.json        # ONB-01~18 (no 95~112)
      ├─ 06-performance.json       # PERF-01~15 (no 113~127)
      ├─ 07-exit.json              # EXIT-01~25 (no 128~152)
      ├─ 08-family.json            # FAM-01~16 (no 153~168)
      ├─ 09-labor.json             # LABOR-01~14 (no 169~182)
      ├─ 10-admin.json             # ADMIN-01~20 (no 183~202)
      ├─ 11-manager.json           # MGR-01~16 (no 203~218)
      └─ 12-advisor.json           # ADV-01~30 (no 219~248)
```

## 3. 데이터 스키마

### 3.1 시드(`src/seeds/*.json`, `data/hr-qa-seeds.json`)

| 필드 | 타입 | 설명 |
|---|---|---|
| `id` | string | 카테고리별 ID (`PAY-01`, `LEAVE-01` 등) |
| `no` | int | 전체 연속 번호 1~248 |
| `category` | string | 12개 카테고리 중 하나 |
| `persona` | string | `employee`, `manager`, `hr`, `employer` |
| `question` | string | 대표 질문 |
| `paraphrases` | string[2] | 자연스러운 질문 바꿔쓰기 2개 |
| `keywords` | string[] | 검색어형 키워드 2개 이상 |
| `answer_short` | string | 핵심 결론 중심의 짧은 답변 |
| `answer_long` | string | 원칙·조건/예외·실무 확인사항을 담은 긴 답변 |
| `legal_basis` | object[] | `{ "law": "법령명", "article": "제○조" }` 형식. 불확실한 조문은 생략하거나 빈 배열 |
| `needs_company_policy` | bool | 회사 규정·계약 확인이 필요한지 |
| `requires_human` | bool | 개인 조회·분쟁·민감 사안으로 담당자/전문가 확인이 필요한지 |
| `sensitivity` | string | `low`, `medium`, `high` |
| `source_note` | string | 작성 취지 메모(공개 FAQ 주제 참고, 원문 복제 아님) |

### 3.2 플랫 Q&A 행(`data/hr-qa-draft.jsonl`)

한 행이 하나의 질문 변형과 답변 쌍입니다. 시드의 핵심 필드에 변형·분할·버전 메타가 추가됩니다.

| 필드 | 설명 |
|---|---|
| `id` | `{seed_id}-v{01..09}` (예: `PAY-01-v01`) |
| `seed_id`, `seed_no` | 원본 시드 ID·번호 |
| `category`, `persona` | 카테고리·페르소나 |
| `style` | 변형 스타일 9종 중 하나 |
| `question`, `seed_question` | 변형 질문·원본 시드 질문 |
| `question_variants` | 같은 시드에서 파생된 9개 질문 목록 |
| `answer`, `answer_style` | 실제 사용하는 답변(`short` 또는 `long`)과 길이 구분 |
| `answer_short`, `answer_long` | 시드의 두 답변 원문 |
| `keywords` | 검색 키워드 |
| `legal_basis` | 법령 근거 태그 배열 |
| `needs_company_policy`, `requires_human`, `sensitivity` | 실무 확인 플래그·민감도 |
| `source` | `[{"type": "synthetic_seed", "id": "<seed_id>"}]` |
| `source_note` | 작성 취지 메모 |
| `split` | `train` 또는 `eval` |
| `last_verified` | `"2026-12-23"` |
| `dataset_version` | `"0.1.0-draft"` |
| `dataset_status` | `"draft_requires_legal_review"` |
| `requires_legal_review` | 항상 `true` |

### 3.3 ChatML 행(`data/hr-qa-chatml*.jsonl`)

```json
{
  "id": "PAY-07-v01",
  "seed_id": "PAY-07",
  "category": "급여·임금명세서·세금",
  "split": "eval",
  "style": "formal_original",
  "messages": [
    {"role": "system", "content": "당신은 대한민국 노동·인사(HR) 실무를 돕는 AI 어시스턴트입니다. ..."},
    {"role": "user", "content": "제 시급이 최저임금보다 낮은 것 같은데 이대로 받아도 되나요?"},
    {"role": "assistant", "content": "최저임금법 제6조에 따라 ...\n\n[참고 법령] 최저임금법 제6조\n[확인 안내] 개별 사실관계·회사 규정에 따라 결론이 달라질 수 있으므로 담당자 또는 전문가 확인이 필요합니다."}
  ],
  "metadata": {
    "persona": "employee",
    "answer_style": "long",
    "legal_basis": [{"law": "최저임금법", "article": "제6조"}],
    "needs_company_policy": false,
    "requires_human": true,
    "sensitivity": "high",
    "source": [{"type": "synthetic_seed", "id": "PAY-07"}],
    "last_verified": "2026-12-23",
    "dataset_status": "draft_requires_legal_review"
  }
}
```

- system 프롬프트에는 일반 원칙, 회사 규정·사실관계 확인, 분쟁 시 전문가 상담 안내를 고정해 두었습니다.
- assistant 답변 끝에는 `legal_basis`가 있을 때 `[참고 법령]`을, `requires_human=true`일 때 `[확인 안내]`를 자동으로 덧붙입니다.

## 4. 증강 방식: 변형 9종

시드 하나당 아래 9개 질문을 생성합니다. 변형별로 `answer_short` 또는 `answer_long`을 연결합니다.

| `style` | 질문 생성 방식 | 답변 |
|---|---|---|
| `formal_original` | 시드 원문 질문 | `answer_long` |
| `paraphrase_short` | `paraphrases[0]` | `answer_short` |
| `paraphrase_formal` | `paraphrases[1]` | `answer_long` |
| `keyword_search` | 키워드 3개를 검색어형으로 결합 | `answer_short` |
| `persona_context` | 페르소나 맥락 문장 + 원문 질문 | `answer_long` |
| `messenger` | 메신저 인사·요청 래퍼 + `paraphrases[0]` | `answer_short` |
| `procedure_focus` | 절차·기한·준비사항 관점 래퍼 + 원문 질문 | `answer_long` |
| `additional_check` | 추가 확인 관점 래퍼 + `paraphrases[1]` | `answer_short` |
| `grounded_detail` | 근거·예외 관점 래퍼 + `paraphrases[1]` | `answer_long` |

## 5. 카테고리별 구성

| # | 카테고리 | 시드 | Q&A 쌍 | train | eval | 시드 ID |
|---:|---|---:|---:|---:|---:|---|
| 1 | 급여·임금명세서·세금 | 24 | 216 | 198 | 18 | PAY-01~PAY-24 |
| 2 | 연차·휴가 | 30 | 270 | 243 | 27 | LEAVE-01~LEAVE-30 |
| 3 | 근태·근로시간·유연근무 | 20 | 180 | 162 | 18 | TIME-01~TIME-20 |
| 4 | 복리후생·4대보험·퇴직연금 | 20 | 180 | 162 | 18 | BEN-01~BEN-20 |
| 5 | 입사·온보딩·인사기록·증명서 | 18 | 162 | 144 | 18 | ONB-01~ONB-18 |
| 6 | 평가·승진·보상·교육·채용 | 15 | 135 | 117 | 18 | PERF-01~PERF-15 |
| 7 | 퇴사·퇴직금·해고 | 25 | 225 | 207 | 18 | EXIT-01~EXIT-25 |
| 8 | 출산·육아·휴직·건강·산재 | 16 | 144 | 126 | 18 | FAM-01~FAM-16 |
| 9 | 고충·괴롭힘·징계·노사 | 14 | 126 | 117 | 9 | LABOR-01~LABOR-14 |
| 10 | 사규·사내행정·총무·보안·IT | 20 | 180 | 162 | 18 | ADMIN-01~ADMIN-20 |
| 11 | 관리자·리더가 HR에 묻는 질문 | 16 | 144 | 126 | 18 | MGR-01~MGR-16 |
| 12 | HR 담당자·사업주가 노무사·전문가에게 묻는 질문 | 30 | 270 | 243 | 27 | ADV-01~ADV-30 |

## 6. Split 정책

- **시드 단위 stratified split**: 카테고리마다 약 10%를 eval 시드로 균등 간격 배정합니다(최소 1개).
- 한 시드에서 파생된 9개 변형은 **모두 같은 split**에 속하므로, 같은 시드의 패러프레이즈가 train과 eval에 동시에 나타나는 누수를 차단합니다.
- 결과: eval 시드 25개 / train 시드 223개, eval 쌍 225개 / train 쌍 2,007개.
- 학습 시에는 `hr-qa-chatml.train.jsonl`, 평가·검증 시에는 `hr-qa-chatml.eval.jsonl`을 사용하세요.

## 7. 법령 근거 태그 주의사항

- `legal_basis`는 답변을 작성할 때 참고한 **법령명·조문 태그**입니다. 전체 210개 시드에 태그가 있으며, 38개 시드는 법령 조문을 특정하기 어렵거나 회사 내부 규정 사안이어서 `legal_basis`가 비어 있습니다.
- 일부 조문은 작성 과정에서 공개 법령 정보를 대조해 수정했습니다. 예: 임금명세서 교부(근로기준법 제48조 제2항), 수습기간 해고예고 예외(같은 법 제26조 제1호, 계속 근로 3개월 미만), 배우자 출산전후휴가(남녀고용평등과 일·가정 양립 지원에 관한 법률 제18조의2, 20일 유급), 임신·산후 여성의 야간·휴일근로 제한 및 시간외근로 한도(근로기준법 제70조·제71조), 직무발명의 권리 귀속·보상(발명진흥법 제10조·제15조), 최저임금 수습 감액(최저임금법 제5조 제2항) 등.
- 다만 **전체 조문·단서·시행령·최신 개정 여부를 전문가가 검수한 것은 아닙니다.** 특히 다음은 배포 전 우선 검수가 필요합니다.
  - 2026년 이후 개정된 근로기준법·남녀고용평등법·고용보험법 등의 조문 번호와 단서
  - 육아휴직·출산휴가·배우자 출산휴가·난임치료휴가·육아기 근로시간 단축의 최신 일수·급여·분할 요건
  - 최저임금액, 4대보험료율, 비과세 한도, 연차·퇴직금 계산 예시의 수치
  - 판례·행정해석 흐름이 언급된 부분(단정적 결론 아님)
  - `article`이 비어 있고 `law`만 있는 항목과 `legal_basis`가 비어 있는 38개 시드
- 법령명 표기는 법령에 따라 `근로자퇴직급여 보장법`, `남녀고용평등과 일·가정 양립 지원에 관한 법률`처럼 공식 명칭을 사용했으나, 약칭·개정 명칭 여부는 검수 시 함께 확인하세요.

## 8. 생성·검증 방법

Python 3.10 이상 표준 라이브러리만 사용합니다.

```bash
# 1) 시드 → 데이터셋 생성 (data/, reports/stats.* 갱신)
python hr-qa-dataset/src/build_dataset.py

# 2) 독립 검증 (reports/validation_report.json 갱신)
python hr-qa-dataset/src/validate_dataset.py
```

현재 검증 결과: **PASS (`errors=0`, `warnings=0`)**

검증 항목:
- 시드 248건·번호 1~248·ID 중복 여부
- 시드당 변형 9개·행 ID 중복·생성 질문 중복 여부
- train/eval split 누수 여부 및 eval 비율
- 답변 길이(`answer_style`)와 `answer` 필드 일치 여부
- ChatML 메시지 role 순서·빈 메시지·`[확인 안내]` 일관성
- train/eval 파일과 전체 ChatML 파일의 ID 일치 여부
- `last_verified`, `dataset_version`, `dataset_status`, `requires_legal_review` 값
- 문자열 깨짐(U+FFFD)·답변/법령 태그 내 비정상 물음표 여부

## 9. 활용 예시

- **SFT**: `hr-qa-chatml.train.jsonl`을 그대로 ChatML 형식으로 사용하고, `eval`로 법령 사실성·확인 안내 준수·페르소나 적합성을 평가합니다.
- **RAG·검색 평가**: `hr-qa-draft.jsonl`의 `question`, `keywords`, `answer_short`, `answer_long`, `legal_basis`, `sensitivity`를 메타데이터로 활용합니다. 법령 원문은 별도로 법제처 국가법령정보 등 신뢰할 수 있는 출처에서 수집·색인해야 합니다.
- **안전 필터·라우팅**: `requires_human=true` 또는 `sensitivity=high`인 질문은 챗봇이 단정적으로 답하지 않고 담당자·전문가 상담으로 유도하는 평가셋으로 활용할 수 있습니다.
- **회사 맞춤형 확장**: `needs_company_policy=true`인 질문은 각 회사의 취업규칙·근로계약·복리후생 규정을 검색해 답변을 보강하는 RAG 시나리오에 적합합니다.

## 10. 출처·라이선스·한계

- **작성 방식**: 공개 FAQ(고용노동부 1350 상담 사례, 노동포털 질의회시, 생활법령 등)의 **주제와 질문 유형을 참고**하되, 원문을 그대로 복제하지 않고 일반 노동법 원칙과 HR 실무 관점에서 새로 작성한 합성 초안입니다.
- **`source` 필드**: 외부 URL·원문 ID가 아니라 합성 시드(`synthetic_seed`)를 가리킵니다. 실제 공공데이터를 수집·색인하기 전에는 각 출처의 이용약관·라이선스·API 키 정책을 별도로 확인해야 합니다.
- **개인정보·실명**: 실존 회사명, 인물, 허위 판례번호, 허위 통계 수치를 의도적으로 넣지 않았습니다. 실제 사용 시에도 개인 급여·건강·징계 정보 등 민감정보를 학습 데이터에 포함하지 않도록 주의하세요.
- **한계**: 법령 검수 전 초안이며, 최신 개정·회사별 규정·개별 사실관계를 반영하지 못할 수 있습니다. 법률 자문, 확정적 권리 판단, 자동화된 징계·해고 의사결정에 그대로 사용하지 마세요.

## 11. 버전 관리 메모

- `0.1.0-draft`: 초기 시드 248건, 12개 카테고리, 9개 변형(2,232쌍), 시드 단위 split, ChatML 변환 및 검증 스크립트 포함.
- 법령 검수 후 `dataset_status`를 `reviewed` 등으로 올리고, `last_verified`를 갱신한 뒤 배포하는 것을 권장합니다.
