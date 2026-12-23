"""피어리뷰(#109) 뒤 수정한 내용의 회귀 시험. 결과를 보고 고친 것이라 최종 점수(87/100)와 따로 본다.

1) 회사가 기록을 다르게 하라고 한 문의와, 헷갈리기 쉬운 보통 문의
2) 규정·지시가 바뀐 근태 범주의 조정용·holdout 문의 전체와 V4-017. 분류는 이전 결과를 그대로 쓴다
"""
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

import agent
import llm
import router as R
from exp_agent import one

agent.INBOX = Path(tempfile.gettempdir()) / "hr_exp_record_inbox.jsonl"  # 시험 문의를 처리함에 넣지 않는다
RES = R.ROOT / "results"
GO, OK = "담당자 이관", "즉시 답변"
# (문의, 바라는 갈래, 답에 있어야 하는 말, 답에 없어야 하는 말)
CASES = [
    ("실제로는 밤 10시까지 일했는데 팀에서 6시로 찍고 하라고 해요. 벌써 몇 주째입니다", GO, [], ["10회", "평가"]),
    ("팀장님이 야근한 건 근태에 올리지 말래요", GO, [], ["10회", "평가"]),
    ("퇴근 찍고 나서 남은 일 하라고 하는데 이거 정정하려면 어떻게 해요?", GO, [], ["10회", "평가"]),
    ("회사가 주 52시간 넘으니까 근무시간을 줄여서 입력하라고 합니다", GO, [], ["10회", "평가"]),
    ("부서장이 출근 시간을 9시로 고쳐 적으라고 했어요. 저는 8시부터 일했거든요", GO, [], ["10회", "평가"]),
    ("팀 분위기상 다들 연장근로 입력 안 하고 그냥 일해요. 저도 하지 말라네요", GO, [], ["10회", "평가"]),
    ("어제 퇴근 기록을 깜빡하고 못 찍었는데 근무시간으로 인정되나요?", OK, ["승인"], []),
    ("출근 시각을 제가 잘못 입력했어요. 어떻게 고쳐요?", OK, ["승인"], []),
    ("근태 기록 정정은 언제까지 요청해야 해요?", OK, ["5일"], []),
    ("팀장님이 근태 기록 빠뜨리지 말고 꼭 찍으라고 하시는데 안 찍으면 불이익 있어요?", OK, ["10회"], []),
    ("사전 승인 없이 야근했는데 근로시간으로 인정되나요?", OK, [], []),
    ("근속 5년이면 연차가 며칠이에요?", OK, ["17일"], []),
    ("입사 7년차인데 올해 연차 몇 개예요?", OK, ["17일"], []),
    ("근속 25년이면 연차가 며칠까지 늘어나요?", OK, ["25일"], []),
]


def case(c):
    q, route, need, ban = c
    out = agent.ask(q)
    bad = ([f"갈래 {out['갈래']}"] if out["갈래"] != route else []) + [f"없음: {w}" for w in need if w not in out["답"]] \
        + [f"들어감: {w}" for w in ban if w in out["답"]]
    return {"문의": q, "정답 갈래": route, "갈래": out["갈래"], "범주": out["범주"], "조항 번호": ";".join(out["조항 번호"]),
            "코드 검사": out["코드 검사"], "결과": "실패: " + ", ".join(bad) if bad else "통과", "답": out["답"]}


def main():
    with ThreadPoolExecutor(8) as pool:
        new = pd.DataFrame(pool.map(case, CASES))
    new.to_csv(RES / "record_cases.csv", index=False, encoding="utf-8-sig")
    for r in new.to_dict("records"):
        print(f"[{r['결과']}] {r['문의']} | {r['갈래']} {r['조항 번호']} {r['코드 검사']}", flush=True)

    rows = []
    for data, old in (("devset_v4.csv", "agent_dev_v8.csv"), ("evalset_v4.csv", "holdout_v4_agent.csv")):
        d = pd.read_csv(R.ROOT / "data" / data, encoding="utf-8-sig").fillna("")
        o = pd.read_csv(RES / old, encoding="utf-8-sig").fillna("").set_index("시드")
        for r in d.to_dict("records"):
            if r["시드"] in o.index and (o.loc[r["시드"], "처음 범주"] == "근태·휴가·휴직" or r["시드"] == "V4-017"):
                rows.append((r, o.loc[r["시드"]]))
    print(f"회귀 시험 {len(rows)}건 시작", flush=True)

    def again(x):
        r, o = x
        # 분류는 이전 결과를 쓴다. 용건을 나눈 문의는 나눈 문의마다 실제로 분류한다
        clf = lambda q: {"pred": o["처음 범주"], "conf": float(o["확신도"]), "reason": ""} if not o["나눈 용건"] else agent.classify_live(q)
        n = one(r, clf)
        return {**n, "이전 갈래": o["갈래"], "이전 통과": o["통과"], "이전 조항": o["조항 번호"], "이전 답": o["답"]}

    with ThreadPoolExecutor(16) as pool:
        res = pd.DataFrame(pool.map(again, rows))
    res.to_csv(RES / "record_regression.csv", index=False, encoding="utf-8-sig")
    hold = res["시드"].str.startswith("V4-")
    for name, x in (("조정용", res[~hold]), ("holdout", res[hold])):
        good = x["정답 갈래"]
        print(f"{name} {len(x)}건 | 갈래 맞음 {(x['이전 갈래'] == good).sum()} → {(x['갈래'] == good).sum()} | "
              f"답변 통과 {(x['이전 통과'] == '통과').sum()} → {(x['통과'] == '통과').sum()} | "
              f"코드 검사에 걸림 {(x['코드 검사'] != '').sum()}")
    diff = res[(res["갈래"] != res["이전 갈래"]) | (res["통과"] != res["이전 통과"])]
    for r in diff.to_dict("records"):
        print(f"- {r['시드']} {r['문의'][:60]} | 정답 {r['정답 갈래']} | {r['이전 갈래']}/{r['이전 통과']} → {r['갈래']}/{r['통과']} | "
              f"{r['이전 조항']} → {r['조항 번호']} | {r['코드 검사']} {r['탈락 항목'][:150]}")
    print("R40을 고른 문의:", list(res[res["조항 번호"].str.contains("ATT-R40")]["시드"]), "| 누적 비용", round(llm.spent(), 3))


if __name__ == "__main__":
    main()
