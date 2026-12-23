"""오답 보완 방법 비교: 조정용 오답 전체 + 맞힌 문의 20건.

다시채점: 같은 답을 채점기에 한 번 더(채점기 흔들림)
대조    : 같은 방법으로 답만 새로 씀(답변 흔들림)
점검    : 초안을 조항과 대조해 빠진 내용을 채움
강한모델: 답변 쓰기만 gpt-6.1-terra
나누기  : 용건이 둘 이상이면 나눠서 각각 처리한 뒤 합침
"""
import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from pydantic import BaseModel, Field

import agent
import exp_agent as E
import grade as G
import llm

STOP = 4.65  # 데모에 쓸 몫을 남긴다
_parse = llm.parse

CHECK_SYSTEM = """직원 HR 문의에 대한 답변 초안을 조항과 대조해 고친다.
1. 문의가 묻는 것을 하나씩 나눠, 조항에 답이 있는데 초안에 없거나 "담당자에게 확인"으로 미룬 것을 찾는다.
2. 고른 조항에서 문의한 직원에게 해당하는 보호(불이익 금지, 비밀 유지, 거절할 수 있음), 할 일(자료 보관, 신청 방법, 기한), 예외가 빠졌는지 찾는다.
3. 묻지 않았고 직원에게 도움도 되지 않는 내용은 뺀다.
4. 고칠 것이 없으면 초안을 그대로 돌려준다. 조항에 없는 내용은 넣지 않는다.
아래 [작성 규칙]은 고친 답에도 그대로 지킨다.
"""
SPLIT_SYSTEM = """직원의 HR 문의에 서로 다른 업무의 용건이 둘 이상 들어 있는지 본다.
- 읽을 규정이나 처리할 부서가 다른 용건일 때만 나눈다. 예) 증명서 발급과 급여일, 노트북 수리와 재택근무, 경조금과 경조휴가.
- 한 제도의 기간·금액·방법을 함께 묻는 것은 나누지 않는다. 상황 설명은 용건이 아니다. 겪은 피해를 말하는 문의는 나누지 않는다.
- 나눌 때는 각각 혼자서도 뜻이 통하는 문의로 쓰고, 나누지 않으면 빈 목록을 돌려준다. 최대 3개.
"""


class Checked(BaseModel):
    missing: list[str] = Field(description="초안에서 빠지거나 잘못된 내용. 없으면 빈 목록")
    answer: str = Field(description="고친 답")


class Split(BaseModel):
    questions: list[str]


def call(space, model, system, user, schema):
    if llm.spent() > STOP:
        raise SystemExit(f"실험 상한 ${STOP}")
    return _parse(space, model, system, user, schema)["data"]


def variant(kind):
    """답변 단계만 바꾼 parse. 나머지 단계는 저장된 답을 그대로 쓴다."""
    def parse(space, model, system, user, schema):
        if space != "answer":
            return _parse(space, model, system, user, schema)
        if kind == "강한모델":
            return _parse("answer_x", G.GRADER, system, user, schema)
        if kind == "대조":
            return _parse("answer_x", model, system + "\n", user, schema)
        rec = _parse(space, model, system, user, schema)
        rules, rest = system.split("\n[이 범주의 처리]\n", 1)
        d = call("improve", model, f"{CHECK_SYSTEM}\n[작성 규칙]\n{rules}\n[이 범주의 처리]\n{rest}",
                 f"{user}\n\n[초안]\n{rec['data']['answer']}", Checked)
        return {**rec, "data": {"answer": d["answer"] if d else rec["data"]["answer"]}}
    return parse


def main():
    df, _ = E.load_eval()
    v7 = pd.read_csv("results/agent_dev_v7.csv").fillna("")
    bad = v7[v7["통과"] != "통과"]["시드"]
    good = v7[(v7["통과"] == "통과") & (v7["답에 넣은 조항"] != "")].sample(20, random_state=7)["시드"]
    rows = df[df["시드"].isin([*bad, *good])].to_dict("records")
    old = v7.set_index("시드")
    clf = E.cv_classifier()
    out = {r["시드"]: {"시드": r["시드"], "문의": r["문의"], "이전": old.loc[r["시드"], "통과"],
                     "이전 답": old.loc[r["시드"], "답"], "이전 탈락": old.loc[r["시드"], "탈락 항목"]} for r in rows}

    def save(kind, r, ans):
        ok, fails = G.grade(r["문의"], ans, r["담을 내용"], r["담으면 안 되는 내용"])
        out[r["시드"]].update({kind: "통과" if ok else "탈락", f"{kind} 답": ans, f"{kind} 탈락": " / ".join(fails)})

    def regrade(r):
        user_ans = out[r["시드"]]["이전 답"]
        ok, fails = G.grade(r["문의"], user_ans + "\n", r["담을 내용"], r["담으면 안 되는 내용"])
        out[r["시드"]].update({"다시채점": "통과" if ok else "탈락", "다시채점 탈락": " / ".join(fails)})

    def split(r):
        d = call("split", agent.MODEL, SPLIT_SYSTEM, f"직원 문의: {r['문의']}", Split)
        qs = d["questions"] if d else []
        out[r["시드"]]["나눈 용건"] = " | ".join(qs)
        if len(qs) > 1:
            save("나누기", r, "\n\n".join(agent.ask(q)["답"] for q in qs))

    with ThreadPoolExecutor(16) as pool:
        list(pool.map(regrade, [r for r in rows if out[r["시드"]]["이전"] != "통과"]))
        list(pool.map(split, rows))
        for kind in ("대조", "점검", "강한모델"):
            llm.parse = variant(kind)
            # 채점은 원래 parse로 흐른다(space가 answer가 아님)
            list(pool.map(lambda r: save(kind, r, agent.ask(r["문의"], classifier=clf)["답"]), rows))
            llm.parse = _parse
            print(kind, "끝", round(llm.spent(), 3), flush=True)
    res = pd.DataFrame(out.values())
    res.to_csv("results/improve_test.csv", index=False, encoding="utf-8-sig")
    f, g = res[res["이전"] != "통과"], res[res["이전"] == "통과"]
    print("다시채점: 오답", len(f), "중 통과", (f["다시채점"] == "통과").sum())
    for k in ("대조", "점검", "강한모델"):
        print(k, "오답 중 통과", (f[k] == "통과").sum(), "/", len(f), "| 맞힌 문의 유지", (g[k] == "통과").sum(), "/", len(g))
    s = res[res.get("나누기", pd.Series(index=res.index)).notna()]
    for x in s.to_dict("records"):
        print("나누기", x["시드"], x["이전"], "→", x["나누기"], "|", x["나눈 용건"], "|", x["나누기 탈락"])
    print("비용", round(llm.spent(), 3))


if __name__ == "__main__":
    main()
