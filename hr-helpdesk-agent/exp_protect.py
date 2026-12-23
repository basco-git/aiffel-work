"""고충 이관 문의에 보호·자료 보관 조항을 항상 붙였을 때의 효과(조정용 고충 이관 전체)."""
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import agent
import exp_agent as E
import grade as G
import llm

HARASS = {f"GRV-R{n:02d}" for n in (2, 3, 4, 5, 7)}
SEXUAL = {f"GRV-R{n:02d}" for n in (8, 9, 10)}
base_gate = agent.gate


def gate(state):
    out = base_gate(state)
    c = out["clauses"]
    if out.get("category", state["category"]) == "고충·징계" and out["route"] == "담당자 이관" and set(c) & (HARASS | SEXUAL):
        must = ["GRV-R18", "GRV-R10" if set(c) & SEXUAL else "GRV-R07"]
        out["clauses"] = must + [x for x in c if x not in must][:3]
    return out


def main():
    df, _ = E.load_eval()
    v7 = pd.read_csv("results/agent_dev_v7.csv").fillna("").set_index("시드")
    rows = df[(df["정답 범주"] == "고충·징계") & (df["갈래"] == "담당자 이관")].to_dict("records")
    clf = E.cv_classifier()
    agent.gate = gate
    agent.GRAPH = agent.build()
    with ThreadPoolExecutor(16) as pool:
        res = list(pool.map(lambda r: E.one(r, clf), rows))
    for x in res:
        x["이전"] = v7.loc[x["시드"], "통과"]
        print(x["시드"], x["이전"], "→", x["통과"], x["조항 번호"], "|", x["탈락 항목"][:120])
    pd.DataFrame(res).to_csv("results/protect_test.csv", index=False, encoding="utf-8-sig")
    print("이전", sum(x["이전"] == "통과" for x in res), "→", sum(x["통과"] == "통과" for x in res), "/", len(res), "비용", round(llm.spent(), 3))
    print(next(x["답"] for x in res if x["시드"] == "GRV-01"))


main()
