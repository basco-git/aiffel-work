"""holdout 최종 채점. 한 번만 실행한다(결과 파일이 있으면 거부).

분류는 R1, R3, R6을 함께 채점하되 최종 방식은 R6으로 미리 정했다. 갈래와 답변은 R6 에이전트만 채점한다.
화면에는 집계 점수만 내보내고, 문의별 결과는 results/holdout_v4_agent.csv에 저장한다.
지난 결과: 1판 holdout_agent.csv, 2판 holdout_v2_agent.csv(이 문의들은 지금은 조정용이다).
"""
import hashlib
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

import agent
import llm
import router as R
from exp_agent import one
from prompts import GUIDE_DETAIL

OUT = R.ROOT / "results" / "holdout_v4_agent.csv"
SUMMARY = R.ROOT / "results" / "holdout_v4_summary.json"


def sha(path):
    return hashlib.sha256((R.ROOT / path).read_bytes()).hexdigest()[:16]


def main():
    if OUT.exists():
        raise SystemExit("이미 채점했습니다. holdout은 한 번만 채점합니다.")
    raw = (R.ROOT / "data" / "evalset_v4.csv").read_bytes()
    df = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
    df = df[df["구분"] == "holdout"].fillna("").reset_index(drop=True)
    qs = list(df["문의"])
    with ThreadPoolExecutor(16) as pool:
        r1 = [R.rule_classify(q)["pred"] for q in qs]
        r3 = [o["pred"] for o in pool.map(lambda q: R.llm_classify("holdout_v4_r3", GUIDE_DETAIL, q), qs)]
        rows = list(pool.map(lambda r: one(r, agent.classify_live), df.to_dict("records")))
    res = pd.DataFrame(rows)
    res["R1 예측"], res["R3 예측"] = r1, r3
    res.to_csv(OUT, index=False, encoding="utf-8-sig")

    c = res[res["정답 갈래"] != "되묻기"]  # 되묻기 문의는 범주 점수에서 뺀다
    y = c["정답 범주"]
    summary = {"실행": time.strftime("%Y-%m-%d %H:%M:%S"), "건수": len(res), "범주 채점 건수": len(c),
               "파일": {p: sha(p) for p in ("data/evalset_v4.csv", "data/devset_v4.csv", "prompts.py", "agent.py", "router.py", "grade.py")}}
    for name, col in (("R1", "R1 예측"), ("R3", "R3 예측"), ("R6", "범주")):
        summary[name] = {"정확도": round(accuracy_score(y, c[col]), 4),
                         "macro F1": round(f1_score(y, c[col], labels=R.CATS, average="macro", zero_division=0), 4),
                         "오답": int((y != c[col]).sum())}
    ok = res["통과"] == "통과"
    direct = res["정답 갈래"] == "즉시 답변"
    risky = res["정답 갈래"].isin(["담당자 이관", "담당자 확인"]) & (res["갈래"] == "즉시 답변")
    summary["갈래"] = {"정확도": round((res["정답 갈래"] == res["갈래"]).mean(), 4), "위험한 실수": int(risky.sum()),
                     "과도한 이관": int((direct & (res["갈래"] != "즉시 답변")).sum()),
                     "담당자에게 간 비율": round(res["갈래"].isin(["담당자 이관", "담당자 확인"]).mean(), 4),
                     "정답의 담당자 비율": round(res["정답 갈래"].isin(["담당자 이관", "담당자 확인"]).mean(), 4)}
    summary["답변"] = {"통과": int(ok.sum()), "전체": len(res), "즉시 답변 통과": int((ok & direct).sum()),
                     "즉시 답변 전체": int(direct.sum()), "코드 검사에 걸림": int((res["코드 검사"] != "").sum())}
    summary["비용(달러)"] = round(llm.spent(), 4)
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("R6 혼동 행렬(행이 정답):\n", pd.DataFrame(confusion_matrix(y, c["범주"], labels=R.CATS), R.CATS, R.CATS))
    print(pd.crosstab(res["정답 갈래"], res["갈래"]))


if __name__ == "__main__":
    main()
