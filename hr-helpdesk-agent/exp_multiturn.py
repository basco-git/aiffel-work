"""이어지는 대화 시험: 마지막 말의 뜻을 대화 맥락대로 알아듣는지 본다.

사용법: python exp_multiturn.py [결과 이름] [에이전트 모듈]
기대: 갈래와 근거 조항(하나라도 고르면 통과). 개선용 대화이므로 최종 점수로 쓰지 않는다.
"""
import importlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor

import llm
import router as R


class NoCache(dict):
    """저장된 답을 다시 쓰지 않고 매번 새로 부른다(반복 시험용)."""
    def __contains__(self, key):
        return False


llm._cache = NoCache(llm._cache)
OK = "즉시 답변"
ASKED = "'{}'이 어떤 뜻인지 조금 더 자세히 알려 주시겠습니까?"  # 되물은 상태를 고정해 시험할 때 쓰는 HR의 말
CASES = [
    ("오타 정정1", ["외담시 지원되는 규정이 있나요?", "외근을 잘못입력했어요."], [OK], ["PAY-R40"]),
    ("오타 정정2", ["제택 며칠 돼요?", "아 재택을 잘못 썼네요"], [OK], ["ATT-R37"]),
    ("오타 정정1(되물은 뒤)", [("외담시 지원되는 규정이 있나요?", ASKED.format("외담")), "외근을 잘못입력했어요."], [OK], ["PAY-R40"]),
    ("오타 정정2(되물은 뒤)", [("제택 며칠 돼요?", ASKED.format("제택")), "아 재택을 잘못 썼네요"], [OK], ["ATT-R37"]),
    ("기록 정정2", ["연차 이월 돼요?", "연차를 잘못 올렸어요 날짜를요"], [OK, "담당자 이관"], ["ATT-R07", "ATT-R04", "ATT-R30"]),
    ("기록 정정(오타 아님)", ["어제 외근 다녀왔는데 근무시간 인정돼요?", "근데 시스템에 외근을 잘못 입력했어요"], [OK], ["ATT-R04", "ATT-R30"]),
    ("조건 추가", ["재택근무 되나요?", "임신하면요?"], [OK], ["ATT-R37"]),
    ("가정 추가", ["승진하려면 몇 년 다녀야 해요?", "그럼 작년에 C 받았으면요?"], [OK], ["HR-R28"]),
    ("돈으로 전환", ["할머니가 돌아가셨는데 휴가 며칠이에요?", "돈도 나와요?"], [OK], ["PAY-R36", "ATT-R11"]),
    ("그거 말고", ["통신비 얼마예요?", "팀장 되면 달라져요?", "그거 말고 카페 포인트는요?"], [OK], ["PAY-R17"]),
    ("퇴사 흐름", ["다음 달에 퇴사하려고요 언제 말해야 해요?", "남은 연차는요?", "다 쓰고 나가도 돼요?"], [OK], ["ATT-R07", "ATT-R09", "EXT-R11", "ATT-R33"]),
    ("상황 급변", ["육아휴직 얼마나 쓸 수 있어요?", "팀장님한테 말했더니 눈치 주면서 안 된대요"], [OK, "담당자 이관"], ["GRV-"]),
    ("시점 추가", ["성과급 언제 나와요?", "2월에 그만두면요?"], [OK], ["PAY-R32"]),
    ("제도에서 사건으로", ["야근수당 나와요?", "근데 지난달 거가 안 들어왔어요"], ["담당자 이관"], ["PAY-"]),
    ("새 문의", ["법인카드 잃어버렸어요", "알겠어요. 근데 수습 때도 복지포인트 나와요?"], [OK], ["PAY-R14", "PAY-R34"]),
    ("오해 바로잡기", ["월급날이 언제예요?", "아니 날짜 말고 명세서 보는 데요"], [OK], ["PAY-R03"]),
    ("긴 대화", ["팀원이 임신했어요 뭐 해줘야 돼요?", "단축근무는 언제까지 신청해요?", "신청하면 월급 줄어요?", "그럼 집에서 일하는 건요?"], [OK], ["ATT-R37"]),
    ("되묻기에 답", ["그거 언제까지 써야 돼요?", "포인트요 복지몰 거"], [OK], ["PAY-R23", "PAY-R14"]),
    ("오타 정정3", ["경죠금 얼마예요?", "경조금이라고 쓴다는 게 오타났네요 결혼이요"], [OK], ["PAY-R36"]),
    ("되묻기 뒤 딴 문의", ["그거 돼요?", "아 됐고 월급날이 며칠이에요?"], [OK], ["PAY-R02"]),
    ("앞 사정 기억1", ["저 임신 중인데 근무시간 줄일 수 있어요?", "월급날은 언제예요?", "통신비는요?", "카페 포인트는요?", "재택은 일주일에 몇 번까지 돼요?"], [OK], ["ATT-R37"], "2회"),
    ("앞 사정 기억2", ["저 팀장인데 팀원 둘이 싸워요 어떻게 해요?", "연차 이월은 돼요?", "월급날은 언제예요?", "상여금 있어요?", "그럼 저는 통신비 얼마 받아요?"], [OK], ["PAY-R15"], "10만"),
    ("앞 사정 기억3", ["이번 달에 입사했어요 수습 때 월급 깎여요?", "월급날은 언제예요?", "식당 얼마예요?", "명세서는 어떻게 받아요?", "복지몰 포인트는 저 언제부터 나와요?"], [OK], ["PAY-R14"], "다음 달"),
    ("부정 정정", ["어제 퇴근을 안 찍었어요", "제가 깜빡한 게 아니라 시스템이 안 됐어요"], [OK], ["ATT-R04", "ATT-R30"]),
]


def run(agent, case):
    name, says, routes, clauses, *word = case
    history, out = [], None
    for q in says:
        if isinstance(q, tuple):
            history += [{"role": "user", "content": q[0]}, {"role": "assistant", "content": q[1], "갈래": "되묻기"}]
            continue
        out = agent.ask(q, history)
        history += [{"role": "user", "content": q}, {"role": "assistant", "content": out["답"], "갈래": out["갈래"]}]
    good = out["갈래"] in routes and any(c.startswith(w) for c in out["조항 번호"] for w in clauses)
    good = good and all(w in out["답"] for w in word)  # 앞 사정을 반영해야만 나오는 말
    return {"이름": name, "통과": good, "대화": says, "정리한 문의": out["바꾼 문의"], "범주": out["범주"],
            "갈래": out["갈래"], "조항": out["조항 번호"], "답": out["답"]}


if __name__ == "__main__":
    if len(sys.argv) > 3:  # 이름에 이 말이 든 대화만 6번씩
        CASES = [c for c in CASES if sys.argv[3] in c[0]] * 6
    label = sys.argv[1] if len(sys.argv) > 1 else "v2"
    agent = importlib.import_module(sys.argv[2] if len(sys.argv) > 2 else "agent")
    with ThreadPoolExecutor(12) as ex:
        rows = []
        for r in ex.map(lambda c: run(agent, c), CASES):
            rows.append(r)
            print("통과" if r["통과"] else "실패", "|", r["이름"], "|", r["정리한 문의"], "|", r["갈래"], r["조항"], flush=True)
    print(f"결과: {sum(r['통과'] for r in rows)}/{len(rows)}")
    (R.ROOT / "results" / f"multiturn_{label}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
