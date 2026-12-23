"""재탐색 효과 확인: 새 문의 40건을 재탐색 끔(off)/켬(on)으로 한 번씩 채점한다.

사용법: python exp_retry.py off | on   (결과 파일이 있으면 거부)
두 실행은 재탐색 여부만 다르고 나머지 코드·규정은 같다.
"""
import sys
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import agent
import router as R
from exp_agent import one

if __name__ == "__main__":
    mode = sys.argv[1]
    agent.RETRY = {"on": True, "off": False}[mode]
    out = R.ROOT / "results" / f"holdout_v3_{mode}.csv"
    if out.exists():
        raise SystemExit("이미 채점했습니다.")
    df = pd.read_csv(R.ROOT / "data" / "evalset_v3.csv", encoding="utf-8-sig").fillna("")
    with ThreadPoolExecutor(12) as pool:
        res = pd.DataFrame(pool.map(lambda r: one(r, agent.classify_live), df.to_dict("records")))
    res.to_csv(out, index=False, encoding="utf-8-sig")
    direct, sent = res["정답 갈래"] == "즉시 답변", ["담당자 이관", "담당자 확인"]
    c = res[res["정답 갈래"] != "되묻기"]
    print(f"[재탐색 {mode}] {len(res)}건 | 처음 분류 정확 {(c['처음 범주'] == c['정답 범주']).sum()}/{len(c)} | "
          f"갈래 {(res['갈래'] == res['정답 갈래']).sum()} | 답변 통과 {(res['통과'] == '통과').sum()} "
          f"(즉시 {((res['통과'] == '통과') & direct).sum()}/{direct.sum()}) | "
          f"위험한 실수 {(res['정답 갈래'].isin(sent) & (res['갈래'] == '즉시 답변')).sum()} | "
          f"과도한 이관·되묻기 {(direct & (res['갈래'] != '즉시 답변')).sum()} | "
          f"다시 찾은 문의 {(res['처음 범주'] != res['범주']).sum()}")
