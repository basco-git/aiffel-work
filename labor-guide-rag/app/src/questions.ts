export type QuestionDomain = 'A' | 'B' | 'C';
export interface StarterQuestion { id: string; title: string; question: string }
export interface QuestionGroup { id: QuestionDomain; name: string; description: string; questions: StarterQuestion[] }

// Questions only — no canned answers. Selecting one fills the same RAG input as typing.
export const QUESTION_GROUPS: QuestionGroup[] = [
  { id: 'A', name: '근로조건', description: '계약 · 임금 · 연차 · 퇴직', questions: [
    { id: 'A-01', title: '근속연수별 연차', question: '연차휴가는 몇 년 근속하면 가산되나요? 총 며칠까지 받을 수 있나요?' },
    { id: 'A-02', title: '연장·야간수당 계산', question: '통상시급 12,000원인 근로자가 오후 10시부터 4시간 연장근로를 했습니다(상시 20명 사업장). 지급할 금액은 얼마인가요?' },
    { id: 'A-03', title: '근로계약서 필수 항목', question: '근로계약서를 쓸 때 어떤 내용을 서면으로 적고 근로자에게 줘야 하나요?' },
    { id: 'A-04', title: '신입사원의 연차', question: '입사 후 3개월 동안 매달 개근한 신입사원에게 지금까지 발생한 연차는 며칠인가요?' },
    { id: 'A-05', title: '퇴직금 계산', question: '1일 평균임금 150,000원인 근로자가 정확히 1년 근무하고 퇴직했습니다. 법정 퇴직금은 얼마인가요?' },
    { id: 'A-06', title: '해고 예고와 수당', question: '직원을 해고하려면 며칠 전에 알려야 하나요? 예고하지 않으면 어떤 수당을 지급해야 하나요?' },
    { id: 'A-07', title: '불리한 취업규칙 변경', question: '노동조합이 없는 회사에서 상여금을 줄이려고 취업규칙을 바꿉니다. 직원의 동의는 어떻게 받아야 하나요?' },
    { id: 'A-08', title: '기간제 2년 초과', question: '기간제 근로자는 최대 몇 년까지 사용할 수 있나요? 2년을 넘기면 무기계약직으로 보나요?' },
  ] },
  { id: 'B', name: '출산·육아', description: '여성 보호 · 배우자 휴가 · 가족돌봄', questions: [
    { id: 'B-01', title: '배우자 출산휴가', question: '배우자 출산전후휴가는 며칠이며 출산 전에도 쓸 수 있나요? 유급인가요?' },
    { id: 'B-02', title: '육아휴직 추가 6개월', question: '육아휴직은 기본 몇 년이며 어떤 경우에 추가 6개월을 사용할 수 있나요?' },
    { id: 'B-03', title: '육아기 근로시간 단축', question: '육아기 근로시간 단축은 자녀가 몇 살까지 가능하고 주당 몇 시간으로 줄일 수 있나요?' },
    { id: 'B-04', title: '난임치료휴가', question: '현재 법령 기준 난임치료휴가는 1년에 며칠까지이며 그중 유급은 며칠인가요?' },
    { id: 'B-05', title: '배우자 유산·사산휴가', question: '배우자가 유산 또는 사산한 경우 회사에 청구할 수 있는 휴가는 며칠이고 언제까지 신청해야 하나요?' },
    { id: 'B-06', title: '가족돌봄휴가와 휴직', question: '가족돌봄휴직과 가족돌봄휴가는 각각 연간 며칠이고 나눠 쓰는 방법은 어떻게 다른가요?' },
    { id: 'B-07', title: '태아검진 시간 보장', question: '임신한 직원이 태아검진에 필요한 시간을 요청하면 허용해야 하나요? 그 시간만큼 임금을 깎아도 되나요?' },
    { id: 'B-08', title: '성희롱 신고 후 보호', question: '직장 내 성희롱 신고를 받으면 사업주는 무엇을 해야 하고 피해자에게 불이익을 줘도 되나요?' },
  ] },
  { id: 'C', name: '기업지원', description: '채용 · 육아지원 · 고용유지 장려금', questions: [
    { id: 'C-01', title: '육아휴직 허용 사업주 지원', question: '2026년 안내 기준, 직원에게 육아휴직을 허용한 우선지원대상기업이 받는 육아휴직지원금은 얼마이고 특례는 무엇인가요?' },
    { id: 'C-02', title: '대체인력지원금', question: '2026년 안내 기준, 30인 미만 기업이 육아휴직 대체인력을 새로 채용하면 지원 상한과 지원 요건은 어떻게 되나요?' },
    { id: 'C-03', title: '동료 업무분담 지원', question: '2026년 안내 기준, 육아휴직자의 업무를 대신한 동료에게 수당을 준 회사는 업무분담지원금을 얼마나 받을 수 있나요?' },
    { id: 'C-04', title: '청년 채용 지원', question: '2026년 청년일자리도약장려금의 수도권과 비수도권 기업 요건은 어떻게 다르고 기업과 청년은 각각 얼마까지 지원받나요?' },
    { id: 'C-05', title: '정년 후 계속고용 지원', question: '2026년 안내 기준, 정년을 연장하거나 정년퇴직자를 재고용한 기업의 계속고용장려금은 지역별로 얼마이고 요건은 무엇인가요?' },
    { id: 'C-06', title: '정규직 전환 지원', question: '2026년 안내 기준, 30인 미만 기업이 기간제 근로자를 정규직으로 전환하면 어떤 요건으로 지원받을 수 있나요?' },
    { id: 'C-07', title: '휴업·휴직 고용유지 지원', question: '2026년 안내 기준, 경영이 어려워 유급휴업이나 유급휴직을 실시한 사업주는 고용유지지원금을 얼마나 오래 받을 수 있나요?' },
    { id: 'C-08', title: '유연근무 장려금', question: '2026년 안내 기준, 재택·원격근무나 선택근무를 도입한 기업이 받을 수 있는 유연근무장려금의 지원 요건과 금액은 무엇인가요?' },
  ] },
];
export const QUESTION_COUNT = QUESTION_GROUPS.reduce((n, g) => n + g.questions.length, 0);
