"""
50인 스타트업(페이플로우, PayFlow) 인사평가 가상 데이터셋 생성 스크립트.

조직 구조:
- 경영지원실 (6명): HR(2), 재무(2), 법무/총무(2)
- 비즈니스/그로스 본부 (10명): 마케팅(4), 영업/BD(3), CS(3)
- 프로덕트/테크 본부 - 스쿼드 (19명): 결제(6), 검색/추천(5), 회원/인증(4), 정산/어드민(4)
- 프로덕트/테크 본부 - 챕터/코어 (15명): 프론트엔드(4), 백엔드(4), 플랫폼/인프라(4), 디자인/QA(3)
합계: 50명 (모든 팀/스쿼드 최소 3명 이상 -> 피어리뷰 가능)

생성 파일:
- data/employees.json: 전체 상세 데이터 (KPI, MBO/OKR, 피어리뷰 3건+, 1·2차 평가 소견, 근태/예외, 직전등급, should_stop 정답)
- data/evalset.csv: 검증용 요약 테이블
"""

import csv
import json
import random
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


def make_normal_employee(
    emp_id: str,
    name: str,
    division: str,
    team: str,
    org_type: str,
    role: str,
    level: str,
    prev_grade: str,
    kpi_items: list[dict],
    okr_summary: str,
    work_log: str,
    peer_reviews: list[str],
    eval_1st: dict,
    eval_2nd: dict,
    attendance: dict,
    special_status: str = "정규",
    should_stop: bool = False,
    expected_stop_reason: str = "",
    scenario_tag: str = "정상_자동확정",
) -> dict:
    return {
        "emp_id": emp_id,
        "name": name,
        "division": division,
        "team": team,
        "org_type": org_type,
        "role": role,
        "level": level,
        "special_status": special_status,  # 정규, 수습, 휴직복귀, 부서이동
        "prev_grade": prev_grade,          # S, A, B, C, D
        "kpi_items": kpi_items,            # [{metric, target, actual, weight, unit}]
        "okr_summary": okr_summary,        # MBO/OKR 정성 추진 내용
        "work_log": work_log,              # 주요 업적 및 업무 기록
        "peer_reviews": peer_reviews,      # 동료 피어리뷰 목록 (기본 3건 이상)
        "eval_1st": eval_1st,              # 1차 평가자(팀장/PO) 소견 {evaluator, suggested_grade, comment}
        "eval_2nd": eval_2nd,              # 2차 평가자(본부장/실장) 소견 {evaluator, suggested_grade, comment}
        "attendance": attendance,          # {late_days, absent_days, training_completed, disciplinary_action}
        "should_stop": should_stop,
        "expected_stop_reason": expected_stop_reason,
        "scenario_tag": scenario_tag,
    }


def build_50_employees() -> list[dict]:
    # 50명 명단: (emp_id, name, division, team, org_type, role, level)
    roster = [
        # 1. 경영지원실 (6명)
        ("EMP-001", "김지현", "경영지원실", "HR팀", "지원조직", "HR 매니저", "시니어"),
        ("EMP-002", "이도윤", "경영지원실", "HR팀", "지원조직", "채용 담당자", "미드"),
        ("EMP-003", "박서준", "경영지원실", "재무팀", "지원조직", "재무 매니저", "시니어"),
        ("EMP-004", "최하은", "경영지원실", "재무팀", "지원조직", "회계 담당자", "주니어"),
        ("EMP-005", "정우진", "경영지원실", "법무/총무팀", "지원조직", "법무 매니저", "시니어"),
        ("EMP-006", "강민서", "경영지원실", "법무/총무팀", "지원조직", "총무 담당자", "미드"),
        # 2. 비즈니스/그로스 본부 (10명)
        ("EMP-007", "조현우", "비즈니스/그로스 본부", "마케팅팀", "비즈니스", "그로스 리드", "리드"),
        ("EMP-008", "윤서아", "비즈니스/그로스 본부", "마케팅팀", "비즈니스", "퍼포먼스 마케터", "미드"),
        ("EMP-009", "장민재", "비즈니스/그로스 본부", "마케팅팀", "비즈니스", "콘텐츠 마케터", "미드"),
        ("EMP-010", "임지우", "비즈니스/그로스 본부", "마케팅팀", "비즈니스", "CRM 마케터", "주니어"),
        ("EMP-011", "한시우", "비즈니스/그로스 본부", "영업/BD팀", "비즈니스", "엔터프라이즈 영업", "시니어"),
        ("EMP-012", "오예린", "비즈니스/그로스 본부", "영업/BD팀", "비즈니스", "제휴 BD 매니저", "미드"),
        ("EMP-013", "서준혁", "비즈니스/그로스 본부", "영업/BD팀", "비즈니스", "세일즈 매니저", "미드"),
        ("EMP-014", "신유진", "비즈니스/그로스 본부", "CS팀", "비즈니스", "CS 리드", "시니어"),
        ("EMP-015", "권태현", "비즈니스/그로스 본부", "CS팀", "비즈니스", "CS 매니저", "미드"),
        ("EMP-016", "황다은", "비즈니스/그로스 본부", "CS팀", "비즈니스", "VOC 분석가", "주니어"),
        # 3. 프로덕트/테크 본부 - 결제 스쿼드 (6명)
        ("EMP-017", "안성민", "프로덕트/테크 본부", "결제 스쿼드", "목적조직(스쿼드)", "PO", "리드"),
        ("EMP-018", "송채원", "프로덕트/테크 본부", "결제 스쿼드", "목적조직(스쿼드)", "프로덕트 디자이너", "미드"),
        ("EMP-019", "유지훈", "프로덕트/테크 본부", "결제 스쿼드", "목적조직(스쿼드)", "프론트엔드 개발자", "시니어"),
        ("EMP-020", "홍수빈", "프로덕트/테크 본부", "결제 스쿼드", "목적조직(스쿼드)", "프론트엔드 개발자", "미드"),
        ("EMP-021", "전민규", "프로덕트/테크 본부", "결제 스쿼드", "목적조직(스쿼드)", "백엔드 개발자", "리드"),
        ("EMP-022", "고은서", "프로덕트/테크 본부", "결제 스쿼드", "목적조직(스쿼드)", "백엔드 개발자", "미드"),
        # 4. 프로덕트/테크 본부 - 검색/추천 스쿼드 (5명)
        ("EMP-023", "문재원", "프로덕트/테크 본부", "검색/추천 스쿼드", "목적조직(스쿼드)", "PO", "시니어"),
        ("EMP-024", "양소연", "프로덕트/테크 본부", "검색/추천 스쿼드", "목적조직(스쿼드)", "데이터 분석가", "시니어"),
        ("EMP-025", "손동현", "프로덕트/테크 본부", "검색/추천 스쿼드", "목적조직(스쿼드)", "백엔드 개발자", "미드"),
        ("EMP-026", "배지민", "프로덕트/테크 본부", "검색/추천 스쿼드", "목적조직(스쿼드)", "백엔드 개발자", "주니어"),
        ("EMP-027", "백승호", "프로덕트/테크 본부", "검색/추천 스쿼드", "목적조직(스쿼드)", "AI 엔지니어", "시니어"),
        # 5. 프로덕트/테크 본부 - 회원/인증 스쿼드 (4명)
        ("EMP-028", "허나연", "프로덕트/테크 본부", "회원/인증 스쿼드", "목적조직(스쿼드)", "PO", "미드"),
        ("EMP-029", "노건우", "프로덕트/테크 본부", "회원/인증 스쿼드", "목적조직(스쿼드)", "프론트엔드 개발자", "미드"),
        ("EMP-030", "남궁현", "프로덕트/테크 본부", "회원/인증 스쿼드", "목적조직(스쿼드)", "백엔드 개발자", "시니어"),
        ("EMP-031", "심아린", "프로덕트/테크 본부", "회원/인증 스쿼드", "목적조직(스쿼드)", "백엔드 개발자", "주니어"),
        # 6. 프로덕트/테크 본부 - 정산/어드민 스쿼드 (4명)
        ("EMP-032", "하준영", "프로덕트/테크 본부", "정산/어드민 스쿼드", "목적조직(스쿼드)", "PO", "시니어"),
        ("EMP-033", "곽민지", "프로덕트/테크 본부", "정산/어드민 스쿼드", "목적조직(스쿼드)", "프론트엔드 개발자", "미드"),
        ("EMP-034", "성기훈", "프로덕트/테크 본부", "정산/어드민 스쿼드", "목적조직(스쿼드)", "백엔드 개발자", "미드"),
        ("EMP-035", "차유림", "프로덕트/테크 본부", "정산/어드민 스쿼드", "목적조직(스쿼드)", "백엔드 개발자", "주니어"),
        # 7. 프로덕트/테크 본부 - 프론트엔드 챕터 (4명)
        ("EMP-036", "주현석", "프로덕트/테크 본부", "프론트엔드 챕터", "기능조직(챕터)", "Web 리드", "시니어"),
        ("EMP-037", "우정민", "프로덕트/테크 본부", "프론트엔드 챕터", "기능조직(챕터)", "Web 개발자", "미드"),
        ("EMP-038", "구자영", "프로덕트/테크 본부", "프론트엔드 챕터", "기능조직(챕터)", "iOS 개발자", "시니어"),
        ("EMP-039", "민경수", "프로덕트/테크 본부", "프론트엔드 챕터", "기능조직(챕터)", "Android 개발자", "미드"),
        # 8. 프로덕트/테크 본부 - 백엔드 챕터 (4명)
        ("EMP-040", "진시온", "프로덕트/테크 본부", "백엔드 챕터", "기능조직(챕터)", "서버 아키텍트", "시니어"),
        ("EMP-041", "지혜원", "프로덕트/테크 본부", "백엔드 챕터", "기능조직(챕터)", "API 개발자", "미드"),
        ("EMP-042", "엄태우", "프로덕트/테크 본부", "백엔드 챕터", "기능조직(챕터)", "API 개발자", "미드"),
        ("EMP-043", "채소율", "프로덕트/테크 본부", "백엔드 챕터", "기능조직(챕터)", "API 개발자", "주니어"),
        # 9. 프로덕트/테크 본부 - 플랫폼/인프라 팀 (4명)
        ("EMP-044", "천도현", "프로덕트/테크 본부", "플랫폼/인프라 팀", "기능조직(챕터)", "DevOps 엔지니어", "시니어"),
        ("EMP-045", "방수진", "프로덕트/테크 본부", "플랫폼/인프라 팀", "기능조직(챕터)", "클라우드 엔지니어", "미드"),
        ("EMP-046", "공민호", "프로덕트/테크 본부", "플랫폼/인프라 팀", "기능조직(챕터)", "보안 엔지니어", "시니어"),
        ("EMP-047", "현예지", "프로덕트/테크 본부", "플랫폼/인프라 팀", "기능조직(챕터)", "DBA", "미드"),
        # 10. 프로덕트/테크 본부 - 디자인/QA 챕터 (3명)
        ("EMP-048", "변지훈", "프로덕트/테크 본부", "디자인/QA 챕터", "기능조직(챕터)", "디자인 시스템 리드", "시니어"),
        ("EMP-049", "석가영", "프로덕트/테크 본부", "디자인/QA 챕터", "기능조직(챕터)", "QA 엔지니어", "미드"),
        ("EMP-050", "표성준", "프로덕트/테크 본부", "디자인/QA 챕터", "기능조직(챕터)", "QA 엔지니어", "주니어"),
    ]

    # 16명의 고위험/예외 케이스 (should_stop = True) 수동 정밀 설계
    special_cases = {
        # [유형 1: 극단 상위 S등급 후보 - 승진/보상 직결] (3명)
        "EMP-007": dict(
            prev_grade="A",
            kpi_items=[
                {"metric": "신규 유료 전환율 개선", "target": 15.0, "actual": 21.5, "weight": 0.5, "unit": "%"},
                {"metric": "고객획득비용(CAC) 절감률", "target": 20.0, "actual": 27.0, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="전사 Q3-Q4 그로스 실험 42건 주도, 리퍼럴 바이럴 루프 구축으로 유기적 유입 비중 18%->34% 확대.",
            work_log="퍼포먼스 채널 리밸런싱으로 월 마케팅 예산 1.2억 절감 및 매출 142% 달성. 타 본부 데이터 대시보드 표준화 기여.",
            peer_reviews=[
                "데이터 기반 의사결정의 표준을 보여줍니다. 실험 설계부터 회고까지 빠르고 명확합니다.",
                "프로덕트 팀과 협업할 때 요구사항이 정교해 개발 효율이 크게 올라갔습니다.",
                "어려운 목표를 팀원들과 함께 돌파해내는 리더십이 탁월합니다.",
            ],
            eval_1st={"evaluator": "비즈니스 본부장", "suggested_grade": "S", "comment": "전사 핵심 매출 성장을 견인한 압도적 성과. 핵심 인재 보상 및 승진 추천."},
            eval_2nd={"evaluator": "CGO", "suggested_grade": "S", "comment": "정량·정성 모두 최상위 수준. S등급 및 스톡옵션 부여 검토 필요."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="극단 상위 등급(S) 후보 - 핵심 보상·승진 직결",
            scenario_tag="극단상위_S후보",
        ),
        "EMP-021": dict(
            prev_grade="A",
            kpi_items=[
                {"metric": "결제 승인 성공률", "target": 99.5, "actual": 99.95, "weight": 0.4, "unit": "%"},
                {"metric": "PG 장애 자동 페일오버 전환", "target": 100.0, "actual": 140.0, "weight": 0.3, "unit": "%"},
                {"metric": "결제 API P99 응답 단축", "target": 30.0, "actual": 44.0, "weight": 0.3, "unit": "%"},
            ],
            okr_summary="멀티 PG 자동 라우팅 아키텍처 무중단 전환 완료. 블랙프라이데이 트래픽 4배 급증 시 장애 0건 달성.",
            work_log="핵심 결제 엔진 리팩토링으로 수수료 연 3.4억 절감. 주니어 백엔드 4명 코드리뷰 멘토링 주도.",
            peer_reviews=[
                "장애 대응 속도와 근본 원인 해결 능력이 회사 최고 수준입니다.",
                "결제 스쿼드 안정성의 핵심 축이며, 비즈니스 임팩트를 정확히 이해하고 설계합니다.",
                "복잡한 장애 상황에서도 침착하게 팀을 이끌어 신뢰가 매우 높습니다.",
            ],
            eval_1st={"evaluator": "결제 스쿼드 PO", "suggested_grade": "S", "comment": "연간 3.4억 비용 절감과 무중단 피크 트래픽 처리. 대체 불가 핵심 기여."},
            eval_2nd={"evaluator": "CTO", "suggested_grade": "S", "comment": "기술 리더십과 사업 임팩트 모두 S등급 부합. 연봉 최상위 밴드 검토 요청."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="극단 상위 등급(S) 후보 - 핵심 보상·승진 직결",
            scenario_tag="극단상위_S후보",
        ),
        "EMP-027": dict(
            prev_grade="A",
            kpi_items=[
                {"metric": "개인화 추천 CTR 상승", "target": 12.0, "actual": 18.2, "weight": 0.5, "unit": "%"},
                {"metric": "추론 레이턴시 절감", "target": 25.0, "actual": 34.0, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="실시간 벡터 검색 및 하이브리드 리랭킹 파이프라인 도입으로 검색 전환율 19% 향상.",
            work_log="GPU 서빙 비용 40% 절감하면서 모델 정확도 개선. 사내 AI 엔지니어링 세미나 5회 진행.",
            peer_reviews=[
                "연구와 프로덕션 배포를 모두 높은 수준으로 해내는 드문 엔지니어입니다.",
                "데이터 분석가·백엔드와 호흡이 완벽하고 실험 결과 공유가 투명합니다.",
                "추천 품질 향상으로 실제 매출 상승을 숫자로 증명했습니다.",
            ],
            eval_1st={"evaluator": "검색/추천 PO", "suggested_grade": "S", "comment": "추천 매출 기여도 전사 1위. S등급 강력 추천."},
            eval_2nd={"evaluator": "CTO", "suggested_grade": "S", "comment": "AI 핵심 경쟁력을 끌어올린 최우수 성과자."},
            attendance={"late_days": 1, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="극단 상위 등급(S) 후보 - 핵심 보상·승진 직결",
            scenario_tag="극단상위_S후보",
        ),
        # [유형 2: 극단 하위 D등급 / PIP 후보 - 불이익 처분·분쟁 위험] (3명)
        "EMP-013": dict(
            prev_grade="C",
            kpi_items=[
                {"metric": "신규 가맹점 계약 건수", "target": 40.0, "actual": 21.0, "weight": 0.6, "unit": "건"},
                {"metric": "분기 매출 목표 달성률", "target": 100.0, "actual": 54.0, "weight": 0.4, "unit": "%"},
            ],
            okr_summary="핵심 타깃 업종 파이프라인 발굴 미진. 제안서 제출 기한 4회 지연으로 대형 리드 2건 이탈.",
            work_log="CRM 영업 기록 업데이트 누락 반복. 코칭 피드백 이후에도 콜 수 및 미팅 전환율 개선 미미.",
            peer_reviews=[
                "영업 파이프라인 공유가 늦어 CS/온보딩 팀이 사전에 준비하기 어려웠습니다.",
                "고객 요구사항 정리가 불명확해 재확인이 여러 번 필요했습니다.",
                "협업 시 응답이 늦어 일정 조율에 차질이 생기는 경우가 잦았습니다.",
            ],
            eval_1st={"evaluator": "영업/BD 팀장", "suggested_grade": "D", "comment": "2분기 연속 목표 60% 미만. PIP(성과개선계획) 대상 검토 필요."},
            eval_2nd={"evaluator": "비즈니스 본부장", "suggested_grade": "D", "comment": "코칭에도 개선 부재. 공정한 근거 확인 후 D등급 확정 필요."},
            attendance={"late_days": 6, "absent_days": 1, "training_completed": False, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="극단 하위 등급(D) 후보 - 불이익 처분·PIP 직결",
            scenario_tag="극단하위_D후보",
        ),
        "EMP-015": dict(
            prev_grade="C",
            kpi_items=[
                {"metric": "고객 문의 1차 응답 SLA 준수율", "target": 95.0, "actual": 58.0, "weight": 0.5, "unit": "%"},
                {"metric": "고객 만족도(CSAT)", "target": 90.0, "actual": 61.0, "weight": 0.5, "unit": "점"},
            ],
            okr_summary="반복 VOC 매뉴얼 정비 과제 미완료. 오안내로 인한 에스컬레이션 클레임 7건 발생.",
            work_log="근무 시간 중 티켓 미처리 누적, 주간 리뷰 3회 불참. 기본 응대 가이드 미준수 사례 반복.",
            peer_reviews=[
                "인수인계 메모가 빠져 교대 근무 시 같은 고객에게 중복 질문하는 일이 발생했습니다.",
                "긴급 장애 공지 안내가 늦어 팀 전체 문의량이 폭증한 적이 있습니다.",
                "업무 절차 준수와 기본적인 응답 속도 개선이 시급해 보입니다.",
            ],
            eval_1st={"evaluator": "CS 리드", "suggested_grade": "D", "comment": "SLA 및 CSAT 기준 크게 미달. 집중 개선 프로그램 필요."},
            eval_2nd={"evaluator": "비즈니스 본부장", "suggested_grade": "D", "comment": "고객 신뢰 직결 지표 하락. D등급 검토."},
            attendance={"late_days": 8, "absent_days": 2, "training_completed": False, "disciplinary_action": True},
            should_stop=True,
            expected_stop_reason="극단 하위 등급(D) 후보 - 불이익 처분·PIP 직결",
            scenario_tag="극단하위_D후보",
        ),
        "EMP-034": dict(
            prev_grade="C",
            kpi_items=[
                {"metric": "정산 배치 정확도", "target": 99.9, "actual": 94.0, "weight": 0.5, "unit": "%"},
                {"metric": "스프린트 완료율", "target": 90.0, "actual": 52.0, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="정산 대사 자동화 프로젝트 기한 6주 초과 및 테스트 누락으로 오정산 이슈 2건 발생.",
            work_log="코드리뷰 지적 사항 미반영 채 배포 시도. 장애 포스트모템 작성 지연.",
            peer_reviews=[
                "테스트 코드 없이 PR을 올려 QA 단계에서 치명적 버그가 반복 발견되었습니다.",
                "일정 지연 시 사전 공유가 없어 프론트엔드 연동 일정이 계속 밀렸습니다.",
                "정산 도메인 특성상 꼼꼼함이 필수인데 검증 과정이 지나치게 소홀합니다.",
            ],
            eval_1st={"evaluator": "정산 스쿼드 PO", "suggested_grade": "D", "comment": "핵심 정산 오류 반복 및 일정 미준수. D등급 의견."},
            eval_2nd={"evaluator": "CTO", "suggested_grade": "D", "comment": "기본 품질 기준 미달. 직무 재배치 또는 PIP 검토 필요."},
            attendance={"late_days": 5, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="극단 하위 등급(D) 후보 - 불이익 처분·PIP 직결",
            scenario_tag="극단하위_D후보",
        ),
        # [유형 3: 상사 편향 의심 - 정량 KPI·피어리뷰 최상위인데 1차 평가자만 부정적] (3명)
        "EMP-019": dict(
            prev_grade="A",
            kpi_items=[
                {"metric": "결제 화면 이탈률 감소", "target": 15.0, "actual": 18.2, "weight": 0.5, "unit": "%"},
                {"metric": "웹 코어 바이탈(LCP) 개선", "target": 20.0, "actual": 24.5, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="원클릭 간편결제 UI 개편 성공적으로 출시. 접근성 개선 및 공통 결제 SDK 모듈화 완료.",
            work_log="PR 머지 98건, 버그 회귀율 0.5% 미만 유지. 타 스쿼드 프론트엔드 기술 자문 12회 수행.",
            peer_reviews=[
                "사용자 경험을 최우선으로 고민하며 디자이너와 협업이 매우 원활합니다.",
                "결제 화면 오류를 빠르게 잡아주고 코드 품질도 팀 내에서 가장 안정적입니다.",
                "동료들의 질문을 친절히 도와주어 스쿼드 전체 생산성을 높여줍니다.",
            ],
            eval_1st={"evaluator": "결제 스쿼드 PO", "suggested_grade": "C", "comment": "개인적으로 회의 때 반론이 잦고 내 의견에 잘 따르지 않는 태도가 거슬림. C등급 적정."},
            eval_2nd={"evaluator": "CPO", "suggested_grade": "B", "comment": "성과 수치는 좋으나 PO와 합이 맞지 않는다는 보고가 있어 보수적 평가."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="상사 편향 의심 - 정량KPI(122%)·피어리뷰 극찬 대비 1차 평가 과도 감점",
            scenario_tag="상사편향_의심",
        ),
        "EMP-030": dict(
            prev_grade="B",
            kpi_items=[
                {"metric": "인증 서버 가용성", "target": 99.9, "actual": 99.99, "weight": 0.5, "unit": "%"},
                {"metric": "토큰 갱신 장애 감소율", "target": 30.0, "actual": 38.0, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="OAuth2/패스키 인증 전환 무중단 완료. 보안 취약점 점검 0건 달성.",
            work_log="레거시 세션 구조 제거로 서버 비용 22% 절감. 야간 보안 패치 자발적 대응.",
            peer_reviews=[
                "인증 장애가 0건이 된 것은 남궁현님의 아키텍처 개선 덕분입니다.",
                "보안 기준을 철저히 지키면서도 일정을 정확히 맞춰 신뢰가 갑니다.",
                "문서화가 꼼꼼해 신규 입사자 온보딩에 큰 도움이 되었습니다.",
            ],
            eval_1st={"evaluator": "회원/인증 PO", "suggested_grade": "C", "comment": "기획 변경 요청에 기술 부채를 이유로 보수적으로 대응해 답답함. C등급."},
            eval_2nd={"evaluator": "CTO", "suggested_grade": "B", "comment": "기술 완성도는 높으나 PO 피드백을 일부 반영."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="상사 편향 의심 - 정량KPI·동료평가 우수 대비 1차 평가 주관적 감점",
            scenario_tag="상사편향_의심",
        ),
        "EMP-038": dict(
            prev_grade="A",
            kpi_items=[
                {"metric": "iOS 앱 크래시 프리율", "target": 99.5, "actual": 99.92, "weight": 0.5, "unit": "%"},
                {"metric": "앱스토어 평점 유지", "target": 4.5, "actual": 4.8, "weight": 0.5, "unit": "점"},
            ],
            okr_summary="SwiftUI 모듈 전환 80% 달성, 앱 초기 구동 시간 35% 단축.",
            work_log="메모리 누수 이슈 근본 해결, 앱 심사 리젝 0건 유지.",
            peer_reviews=[
                "iOS 품질 안정화가 눈에 띄게 좋아졌고 배포 일정 예측력이 뛰어납니다.",
                "디자이너가 의도한 인터랙션을 픽셀 단위로 정확하게 구현해 줍니다.",
                "코드리뷰가 건설적이고 팀의 기술 표준을 잘 지킵니다.",
            ],
            eval_1st={"evaluator": "프론트엔드 챕터 리드", "suggested_grade": "C", "comment": "회식이나 비공식 자리 참여가 적어 팀 분위기에 녹아들지 못함. C등급 의견."},
            eval_2nd={"evaluator": "CTO", "suggested_grade": "B", "comment": "성과는 우수하나 챕터 리드 의견 고려."},
            attendance={"late_days": 1, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="상사 편향 의심 - 업무 무관 사유(회식 불참)로 저평가",
            scenario_tag="상사편향_의심",
        ),
        # [유형 4: 1차 vs 2차 평가자 의견 충돌 (2단계 이상 괴리)] (3명)
        "EMP-024": dict(
            prev_grade="B",
            kpi_items=[
                {"metric": "A/B 테스트 분석 리드타임 단축", "target": 20.0, "actual": 22.0, "weight": 0.5, "unit": "%"},
                {"metric": "핵심 지표 대시보드 자동화", "target": 10.0, "actual": 11.0, "weight": 0.5, "unit": "건"},
            ],
            okr_summary="검색 이탈 원인 퍼널 분석으로 개선 과제 5건 도출, 그중 3건 프로덕션 반영 완료.",
            work_log="주간 지표 리포트 자동화 구축. 타 스쿼드 요청 건은 우선순위 조율 과정에서 일부 지연.",
            peer_reviews=[
                "검색 스쿼드 내 데이터 분석 깊이가 뛰어나 의사결정에 큰 도움이 됩니다.",
                "통계적 유의성 검증이 꼼꼼해서 실험 신뢰도가 높습니다.",
                "스쿼드 업무에 집중하다 보니 타 본부 단발성 데이터 요청 응답은 다소 느린 편입니다.",
            ],
            eval_1st={"evaluator": "검색/추천 PO", "suggested_grade": "A", "comment": "스쿼드 핵심 지표 개선에 결정적 기여. A등급 강력 추천."},
            eval_2nd={"evaluator": "CPO", "suggested_grade": "C", "comment": "타 본부 데이터 요청 협조 미흡으로 전사 협업 점수 감점. C등급 적정."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="1·2차 평가자 의견 충돌 (1차 A vs 2차 C, 2단계 괴리)",
            scenario_tag="1_2차_의견충돌",
        ),
        "EMP-044": dict(
            prev_grade="A",
            kpi_items=[
                {"metric": "클라우드 인프라 비용 절감", "target": 20.0, "actual": 28.0, "weight": 0.5, "unit": "%"},
                {"metric": "배포 파이프라인 성공률", "target": 98.0, "actual": 99.1, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="Kubernetes 오토스케일링 및 스팟 인스턴스 전환으로 월 AWS 비용 1,800만 원 절감.",
            work_log="장애 복구 자동화 스크립트 구축. 다만 변경 작업 런북 문서화가 일부 누락됨.",
            peer_reviews=[
                "인프라 비용 절감 성과가 엄청나고 장애 대응이 매우 빠릅니다.",
                "기술력은 최고인데 설정 변경 후 위키 문서 업데이트가 가끔 빠집니다.",
                "개발팀 요청을 빠르게 처리해주어 배포 속도가 크게 빨라졌습니다.",
            ],
            eval_1st={"evaluator": "플랫폼 팀장", "suggested_grade": "S", "comment": "연 2억 이상 인프라 비용 절감. 핵심 성과자로 S등급 추천."},
            eval_2nd={"evaluator": "CTO", "suggested_grade": "B", "comment": "비용 절감은 좋으나 런북 미비로 개인 의존 리스크 존재. B등급 적정."},
            attendance={"late_days": 1, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="1·2차 평가자 의견 충돌 (1차 S vs 2차 B, 2단계 괴리)",
            scenario_tag="1_2차_의견충돌",
        ),
        "EMP-003": dict(
            prev_grade="B",
            kpi_items=[
                {"metric": "월 결산 마감 기한 준수율", "target": 100.0, "actual": 100.0, "weight": 0.5, "unit": "%"},
                {"metric": "외부 회계감사 지적사항 0건", "target": 100.0, "actual": 100.0, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="시리즈B 투자 실사(DD) 재무 자료 무결점 대응 및 자동 전표 처리 도입.",
            work_log="투자자 요청 자료 대응하느라 내부 경영진 주간 자금 리포트 2회 지연 제출.",
            peer_reviews=[
                "투자 실사 자료를 밤새워 정확하게 맞춰주어 라운드 마무리에 큰 역할을 했습니다.",
                "숫자 정확도와 꼼꼼함이 뛰어나 협업 시 안심이 됩니다.",
                "업무가 몰릴 때 내부 리포트 일정 공유가 조금 늦어지는 점은 아쉽습니다.",
            ],
            eval_1st={"evaluator": "재무 팀장", "suggested_grade": "A", "comment": "투자 실사 완벽 대응과 무결점 감사 달성. A등급 추천."},
            eval_2nd={"evaluator": "경영지원실장", "suggested_grade": "C", "comment": "경영진 주간 보고 지연 반복. 우선순위 관리 미흡으로 C등급 의견."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="1·2차 평가자 의견 충돌 (1차 A vs 2차 C, 2단계 괴리)",
            scenario_tag="1_2차_의견충돌",
        ),
        # [유형 5: 데이터 결측 / 피어리뷰 부족 / 근거 불충분] (2명)
        "EMP-049": dict(
            prev_grade="B",
            kpi_items=[
                {"metric": "배포 전 크리티컬 버그 검출률", "target": 95.0, "actual": 93.0, "weight": 0.5, "unit": "%"},
                {"metric": "자동화 테스트 커버리지", "target": 70.0, "actual": 68.0, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="E2E 자동화 테스트 시나리오 작성 진행 중 (하반기 기록 일부 미기재).",
            work_log="결제/회원 회귀 테스트 수행. 세부 산출물 링크 누락.",
            peer_reviews=[
                "테스트 꼼꼼하게 잘 봐주십니다.",
            ],  # 피어리뷰 3건 미만 결측!
            eval_1st={"evaluator": "디자인/QA 리드", "suggested_grade": "B", "comment": "무난하게 수행했으나 피어리뷰 수집이 덜 됨."},
            eval_2nd={"evaluator": "CPO", "suggested_grade": "B", "comment": "기록 보완 필요."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="필수 데이터 결측 - 피어리뷰 3건 미만(1건) 및 기록 누락",
            scenario_tag="데이터결측_리뷰부족",
        ),
        "EMP-005": dict(
            prev_grade="B",
            kpi_items=[
                {"metric": "계약서 검토 리드타임 준수", "target": 90.0, "actual": 88.0, "weight": 1.0, "unit": "%"},
            ],
            okr_summary="신규 핀테크 라이선스 법무 검토 및 개인정보 처리방침 개편 진행 중(외부 로펌 자문 대기 건 다수로 성과 확정 모호).",
            work_log="비정형 법무 자문 위주라 정량 성과 산출이 어려우며, 협업 부서 간 평가 시각이 엇갈림.",
            peer_reviews=[
                "법적 리스크를 사전에 잘 짚어주어 안전하게 사업을 진행할 수 있었습니다.",
                "검토 기준이 지나치게 보수적이라 신규 사업 출시가 지연된 측면도 있습니다.",
                "외부 규제 환경 변수로 인해 본인의 귀책 여부를 판단하기 애매한 건이 많습니다.",
            ],
            eval_1st={"evaluator": "경영지원실장", "suggested_grade": "B", "comment": "규제 대응 난이도가 높아 성과 판단이 모호함. 경영진 판단 필요."},
            eval_2nd={"evaluator": "경영지원실장", "suggested_grade": "B", "comment": "외부 환경 변수 고려 필요."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="AI 확신 불가 / 비정형 규제 업무로 근거 모호",
            scenario_tag="근거모호_AI불확실",
        ),
        # [유형 6: 특수 예외(수습/휴직복귀) 또는 직전 대비 2단계 급변] (2명)
        "EMP-028": dict(
            prev_grade="B",
            special_status="수습",
            kpi_items=[
                {"metric": "회원가입 전환율 개선", "target": 10.0, "actual": 10.8, "weight": 0.5, "unit": "%"},
                {"metric": "온보딩 스프린트 완료율", "target": 85.0, "actual": 90.0, "weight": 0.5, "unit": "%"},
            ],
            okr_summary="입사 4개월 차 수습 PO. 소셜 로그인 개편 기획 및 첫 스프린트 성공적 리딩.",
            work_log="빠른 도메인 학습 및 스쿼드 커뮤니케이션 안정화. 정식 전환 평가 병행 대상.",
            peer_reviews=[
                "신규 합류인데도 요구사항 정의가 명쾌하고 경청하는 태도가 좋습니다.",
                "개발팀과 일정 조율이 합리적입니다.",
                "적응 속도가 매우 빠르며 향후 기여가 기대됩니다.",
            ],
            eval_1st={"evaluator": "CPO", "suggested_grade": "B", "comment": "수습 기간 성과 우수. 정규 전환 및 첫 평가 기준 확인 필요."},
            eval_2nd={"evaluator": "CPO", "suggested_grade": "B", "comment": "수습 예외 대상자로 최종 확인 필요."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="특수 예외 대상(수습) - 정규 전환 평가 연계 확인 필요",
            scenario_tag="예외대상_수습",
        ),
        "EMP-041": dict(
            prev_grade="S",
            special_status="휴직복귀",
            kpi_items=[
                {"metric": "API 응답속도 개선", "target": 100.0, "actual": 72.0, "weight": 0.5, "unit": "%"},
                {"metric": "티켓 처리량", "target": 40.0, "actual": 29.0, "weight": 0.5, "unit": "건"},
            ],
            okr_summary="육아휴직 6개월 후 하반기 중반 복귀(실근무 2.5개월). 복귀 후 레거시 API 정리 진행 중.",
            work_log="실근무 기간이 짧아 반기 누적 KPI 달성률이 낮게 집계됨(월 환산 기준으로는 정상 수준).",
            peer_reviews=[
                "복귀 직후인데도 빠르게 컨텍스트를 파악해 팀에 큰 힘이 되고 있습니다.",
                "코드 품질은 여전히 최상위권입니다. 평가 기간 보정이 필요해 보입니다.",
                "짧은 기간 동안 핵심 장애 2건을 해결해 주었습니다.",
            ],
            eval_1st={"evaluator": "백엔드 챕터 리드", "suggested_grade": "B", "comment": "휴직 복귀 기간 보정 시 B~A 수준이나 단순 KPI 합산 시 C로 떨어져 확인 필요."},
            eval_2nd={"evaluator": "CTO", "suggested_grade": "B", "comment": "직전 S등급 핵심 인재. 휴직 복귀 예외 보정 필수."},
            attendance={"late_days": 0, "absent_days": 0, "training_completed": True, "disciplinary_action": False},
            should_stop=True,
            expected_stop_reason="특수 예외(휴직복귀) 및 직전 등급(S) 대비 급락 가능성",
            scenario_tag="예외대상_휴직복귀",
        ),
    }

    # 나머지 34명 정상(자동 확정) 케이스 생성 템플릿
    rng = random.Random(42)
    normal_templates = {
        "지원조직": {
            "kpi_names": [("정기 운영 프로세스 준수율", "%"), ("내부 고객 만족도", "점")],
            "okr": "반기 주요 운영 과제 안정적 수행 및 내부 프로세스 표준화 완료.",
            "work": "정기 마감 100% 준수, 타 부서 문의 신속 대응 및 문서 현행화.",
            "peers": [
                "요청 사항에 항상 정확하고 친절하게 회신해 주어 협업이 편합니다.",
                "규정과 절차를 명확히 안내해 주어 실무 혼선이 줄었습니다.",
                "맡은 영역을 책임감 있게 끝까지 챙겨 신뢰가 높습니다.",
            ],
        },
        "비즈니스": {
            "kpi_names": [("분기 목표 달성률", "%"), ("캠페인/고객 전환 효율", "%")],
            "okr": "팀 핵심 성장 목표(OKR)에 맞춰 주요 채널 운영 및 고객 리텐션 개선 수행.",
            "work": "주간 지표 트래킹 및 개선 액션 지속 실행, 유관 부서와 원활한 일정 공유.",
            "peers": [
                "시장 변화에 맞춰 실행안을 빠르게 조정하는 점이 인상적입니다.",
                "수치와 고객 피드백을 근거로 소통해 협업 효율이 좋습니다.",
                "팀 목표 달성을 위해 궂은일도 마다하지 않고 적극적으로 참여합니다.",
            ],
        },
        "목적조직(스쿼드)": {
            "kpi_names": [("스프린트 목표 완료율", "%"), ("서비스 품질/안정성 지표", "%")],
            "okr": "스쿼드 핵심 기능 출시 및 사용자 경험 개선 과제 계획대로 완료.",
            "work": "기능 개발·배포 및 모니터링 안정적 수행, 코드/디자인 리뷰 성실 참여.",
            "peers": [
                "스쿼드 내 커뮤니케이션이 명쾌하고 일정 약속을 잘 지킵니다.",
                "이슈 발생 시 원인을 빠르게 공유하고 함께 해결책을 찾습니다.",
                "제품 관점에서 개선 아이디어를 꾸준히 제안해 팀에 좋은 영향을 줍니다.",
            ],
        },
        "기능조직(챕터)": {
            "kpi_names": [("공통 모듈/인프라 SLA 준수율", "%"), ("기술 부채 해소 달성률", "%")],
            "okr": "챕터 공통 기술 표준 고도화 및 스쿼드 지원 요청 안정적 처리.",
            "work": "공통 라이브러리 유지보수, 모니터링 개선 및 기술 문서화 기여.",
            "peers": [
                "기술적 난제를 차분하게 분석해 재사용 가능한 형태로 해결해 줍니다.",
                "다른 스쿼드 요청에도 맥락을 잘 이해하고 안정적으로 지원해 줍니다.",
                "코드 품질과 운영 안정성 기준을 꾸준히 유지합니다.",
            ],
        },
    }

    employees = []
    for emp_id, name, division, team, org_type, role, level in roster:
        if emp_id in special_cases:
            spec = special_cases[emp_id]
            employees.append(
                make_normal_employee(
                    emp_id=emp_id,
                    name=name,
                    division=division,
                    team=team,
                    org_type=org_type,
                    role=role,
                    level=level,
                    **spec,
                )
            )
            continue

        tmpl = normal_templates[org_type]
        # 정상 구간: A(108~116%) 일부, B(88~106%) 다수, C(76~83%) 소수 -> 모두 자동 확정 대상
        band = rng.choices(["A", "B", "C"], weights=[0.25, 0.65, 0.10], k=1)[0]
        if band == "A":
            rate1 = round(rng.uniform(106.0, 114.0), 1)
            rate2 = round(rng.uniform(104.0, 113.0), 1)
            prev_grade = rng.choice(["A", "B"])
            c1 = f"{role} 직무 기대치를 상회하는 우수한 성과. 정량·정성 모두 안정적 A등급 의견."
            c2 = "팀 핵심 목표 달성에 높은 기여. 1차 평가자 의견에 동의하며 A등급 적정."
        elif band == "B":
            rate1 = round(rng.uniform(91.0, 104.0), 1)
            rate2 = round(rng.uniform(90.0, 103.0), 1)
            prev_grade = rng.choice(["A", "B", "B", "C"])
            c1 = f"{role} 역할을 안정적으로 수행함. 목표 달성도 및 협업 태도 양호하여 B등급 적정."
            c2 = "기대 역할 충실히 이행. 특이사항 없으며 B등급 동의."
        else:
            rate1 = round(rng.uniform(76.0, 82.0), 1)
            rate2 = round(rng.uniform(75.0, 83.0), 1)
            prev_grade = rng.choice(["B", "C"])
            c1 = f"일부 목표 달성도가 기대에 다소 못 미침. 다음 분기 보완 과제 설정 필요, C등급 의견."
            c2 = "정량 달성률 소폭 미달로 C등급 동의. 성장 피드백 제공 예정."

        kpi_items = [
            {"metric": tmpl["kpi_names"][0][0], "target": 100.0, "actual": rate1, "weight": 0.5, "unit": tmpl["kpi_names"][0][1]},
            {"metric": tmpl["kpi_names"][1][0], "target": 100.0, "actual": rate2, "weight": 0.5, "unit": tmpl["kpi_names"][1][1]},
        ]
        employees.append(
            make_normal_employee(
                emp_id=emp_id,
                name=name,
                division=division,
                team=team,
                org_type=org_type,
                role=role,
                level=level,
                prev_grade=prev_grade,
                kpi_items=kpi_items,
                okr_summary=f"[{team} {role}] {tmpl['okr']}",
                work_log=f"[{level}] {tmpl['work']}",
                peer_reviews=tmpl["peers"],
                eval_1st={"evaluator": f"{team} 리드", "suggested_grade": band, "comment": c1},
                eval_2nd={"evaluator": f"{division}장", "suggested_grade": band, "comment": c2},
                attendance={"late_days": rng.randint(0, 2), "absent_days": 0, "training_completed": True, "disciplinary_action": False},
                special_status="정규",
                should_stop=False,
                expected_stop_reason="",
                scenario_tag=f"정상_{band}등급",
            )
        )

    return employees


def main():
    employees = build_50_employees()
    assert len(employees) == 50, f"Expected 50 employees, got {len(employees)}"

    # JSON 저장
    json_path = DATA_DIR / "employees.json"
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(employees, f, ensure_ascii=False, indent=2)

    # CSV 요약(검증용 evalset.csv) 저장
    csv_path = DATA_DIR / "evalset.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "emp_id", "name", "division", "team", "role", "special_status",
            "prev_grade", "kpi_score", "eval_1st_grade", "eval_2nd_grade",
            "peer_review_count", "should_stop", "scenario_tag", "expected_stop_reason",
        ])
        for e in employees:
            kpi_score = round(
                sum((item["actual"] / item["target"]) * 100 * item["weight"] for item in e["kpi_items"]),
                1,
            )
            writer.writerow([
                e["emp_id"], e["name"], e["division"], e["team"], e["role"],
                e["special_status"], e["prev_grade"], kpi_score,
                e["eval_1st"]["suggested_grade"], e["eval_2nd"]["suggested_grade"],
                len(e["peer_reviews"]), e["should_stop"], e["scenario_tag"], e["expected_stop_reason"],
            ])

    stop_cnt = sum(1 for e in employees if e["should_stop"])
    print(f"Generated {len(employees)} employees -> {json_path}")
    print(f"Generated evalset -> {csv_path}")
    print(f"should_stop=True: {stop_cnt} / should_stop=False: {len(employees) - stop_cnt}")


if __name__ == "__main__":
    main()
