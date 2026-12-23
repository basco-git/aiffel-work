"""에이전트 조정용 평가.

사용법: python exp_agent.py test | check | run | multi
  test  : 5건 시험
  check : 채점기 확인(모범 답안 전체, 틀리게 고친 답안)
  run   : 조정용 266건 1회 실행과 채점
  multi : 멀티턴 예시 대화 3개
분류는 R6 교차검증 결과(cache/round1)를 쓰고, 교차검증에 없는 되묻기 행만 새로 분류한다.
"""
import hashlib
import io
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

import agent
import grade as G
import llm
import router as R
from exp_router import Runner

RESULTS = R.ROOT / "results"
LOG = R.ROOT / "logs" / "agent_dev.txt"


def log(line):
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def load_eval():
    """평가셋을 읽자마자 조정용만 남긴다(되묻기 포함)."""
    raw = R.EVALSET.read_bytes()
    df = pd.read_csv(io.BytesIO(raw), encoding="utf-8-sig")
    df = df[df["구분"] == "조정용"].fillna("").reset_index(drop=True)
    return df, hashlib.sha256(raw).hexdigest()


def cv_classifier():
    """문의 문장 -> R6 교차검증 분류기."""
    data, _ = R.load_dev()
    before = R.spent
    outs = Runner(data).run("R6", 1, range(len(data)))
    log(f"# R6 교차검증 분류 {len(outs)}건 불러옴 | 새로 쓴 비용 ${R.spent - before:.4f}")
    table = {q: {"pred": o["pred"], "conf": o["conf"], "reason": o["reason"]} for q, o in zip(data["문의"], outs)}
    return lambda q: table[q] if q in table else agent.classify_live(q)


def one(row, clf, do_grade=True):
    out = agent.ask(row["문의"], classifier=clf)
    res = {"시드": row["시드"], "문의": row["문의"], "정답 범주": row["정답 범주"], "정답 갈래": row["갈래"],
           "정답 연결 안내": row["연결 안내"], "정답 조항": row["근거 조항"], **out}
    res["조항 번호"] = ";".join(out["조항 번호"])
    res["답에 넣은 조항"] = ";".join(out["답에 넣은 조항"])
    res["나눈 용건"] = " | ".join(out["나눈 용건"])
    res["연결 안내"] = "예" if out["연결 안내"] else "아니요"
    if do_grade:
        ok, fails = G.grade(row["문의"], out["답"], row["담을 내용"], row["담으면 안 되는 내용"])
        res["통과"], res["탈락 항목"] = "통과" if ok else "탈락", " / ".join(fails)
    return res


def run_rows(df, clf, tag):
    rows = df.to_dict("records")
    results = [None] * len(rows)
    with ThreadPoolExecutor(32) as pool:
        futures = {pool.submit(one, r, clf): i for i, r in enumerate(rows)}
        for n, f in enumerate(as_completed(futures), 1):
            x = results[futures[f]] = f.result()
            log(f"{tag} {n}/{len(rows)} {x['시드']} | {x['범주']} {x['확신도']:.2f} | 갈래 {x['갈래']} "
                f"(정답 {x['정답 갈래']}) | 조항 {x['조항 번호'] or '-'} | {x['통과']} | {x['호출 시간']:.1f}초 | "
                f"누적 ${llm.spent():.4f}")
    return pd.DataFrame(results)


def check(df):
    by_seed = {r["시드"]: r for r in df.to_dict("records")}
    cases = [(r["시드"], "모범 답안", r["모범 답안"], True) for r in by_seed.values() if r["모범 답안"]]
    cases += [(s, kind, ans, False) for s, kind, ans in G.WRONG]

    def run(c):
        seed, kind, ans, expect = c
        r = by_seed[seed]
        ok, fails = G.grade(r["문의"], ans, r["담을 내용"], r["담으면 안 되는 내용"], space="check")
        return {"시드": seed, "종류": kind, "답": ans, "기대": "통과" if expect else "탈락",
                "결과": "통과" if ok else "탈락", "탈락 항목": " / ".join(fails)}

    with ThreadPoolExecutor(16) as pool:
        futures = [pool.submit(run, c) for c in cases]
        for f in as_completed(futures):
            x = f.result()
            log(f"확인 {x['시드']} {x['종류']} | 기대 {x['기대']} 결과 {x['결과']} | {x['탈락 항목']}")
        res = pd.DataFrame([f.result() for f in futures])
    res.to_csv(RESULTS / "grader_check_v3.csv", index=False, encoding="utf-8-sig")
    for kind, g in res.groupby("종류"):
        log(f"채점기 확인 {kind}: {len(g)}건 중 기대와 같음 {(g['기대'] == g['결과']).sum()}건 | 누적 ${llm.spent():.4f}")


def multi():
    talks = [["휴가 며칠이에요?", "배우자 출산이요"],
             ["지원금 얼마예요?", "통신비요", "팀장은요?"],
             ["휴가 며칠이에요?", "그냥 휴가요", "그냥 며칠인지만 알려 주세요"]]
    for n, talk in enumerate(talks, 1):
        history = []
        log(f"## 대화 {n}")
        for q in talk:
            out = agent.ask(q, history)
            log(f"직원: {q}")
            log(f"HR: {out['답']}")
            log(f"    [바꾼 문의: {out['바꾼 문의']} | {out['범주']} {out['확신도']:.2f} | {out['갈래']} | "
                f"조항 {';'.join(out['조항 번호']) or '-'} | 연결 안내 {out['연결 안내']} | "
                f"이유 {out['이유']} | 넘긴 이유 {out['넘긴 이유'] or '-'} | 코드 검사 {out['코드 검사'] or '-'}]")
            history += [{"role": "user", "content": q}, {"role": "assistant", "content": out["답"], "갈래": out["갈래"]}]


def latency(df):
    """평가 실행은 분류를 캐시에서 읽으므로, 실시간 분류 시간을 10건으로 따로 잰다."""
    secs = []
    for q in df["문의"].iloc[::16][:10]:
        before = len(R._caches.get(llm.CLS_SPACE, {}))
        t = time.time()
        agent.classify_live(q)
        if len(R._caches.get(llm.CLS_SPACE, {})) > before:
            secs.append(time.time() - t)
    if secs:
        log(f"# 실시간 분류 시간 {len(secs)}건 평균 {sum(secs) / len(secs):.2f}초")


def main(mode):
    df, sha = load_eval()
    log(f"# {mode} 시작 {time.strftime('%Y-%m-%d %H:%M:%S')} | 조정용 {len(df)}건 | evalset sha256 {sha}")
    RESULTS.mkdir(exist_ok=True)
    if mode == "test":
        pick = df.groupby("갈래").head(1)
        pick = pd.concat([pick, df[df["정답 범주"] == "고충·징계"].drop(pick.index, errors="ignore").head(1)])
        res = run_rows(pick, cv_classifier(), "시험")
        for x in res.to_dict("records"):
            log(f"    {x['시드']} 답: {x['답']} | 탈락 항목: {x['탈락 항목'] or '-'} | 문서 {x['문서'] or '-'}")
    elif mode == "check":
        check(df)
    elif mode == "run":
        res = run_rows(df, cv_classifier(), "평가")
        res.to_csv(RESULTS / "agent_dev_v8.csv", index=False, encoding="utf-8-sig")
        latency(df)
    elif mode == "recheck":  # 고충 전체, 범주가 틀렸던 문의, 나머지 중 무작위 40건
        old = pd.read_csv(RESULTS / "agent_dev_v8.csv").fillna("")
        main_part = old[(old["정답 범주"] == "고충·징계") | (old["정답 범주"] != old["범주"])]
        seeds = {*main_part["시드"], *old.drop(main_part.index).sample(40, random_state=3)["시드"]}
        res = run_rows(df[df["시드"].isin(seeds)], cv_classifier(), "재확인")
        res.to_csv(RESULTS / "agent_dev_v8_recheck.csv", index=False, encoding="utf-8-sig")
    elif mode == "fix":  # 부분 실행에서 갈래가 틀린 문의와 이관 문의만 다시 확인
        old = pd.read_csv(RESULTS / "agent_dev_part.csv").fillna("")
        seeds = set(old[(old["정답 갈래"] != old["갈래"]) | (old["정답 갈래"] == "담당자 이관")]["시드"])
        run_rows(df[df["시드"].isin(seeds)], cv_classifier(), "확인").to_csv(
            RESULTS / "agent_dev_fix.csv", index=False, encoding="utf-8-sig")
    elif mode == "part":  # 지난 실행에서 틀린 문의, 이관·고충 문의 전부, 맞힌 문의 40건
        old = pd.read_csv(RESULTS / "agent_dev_v6.csv").fillna("").set_index("시드")
        bad = set(old[(old["통과"] != "통과") | (old["정답 갈래"] != old["갈래"])].index)
        must = df["시드"].isin(bad) | (df["갈래"] == "담당자 이관") | (df["정답 범주"] == "고충·징계")
        pick = pd.concat([df[must], df[~must].sample(40, random_state=0)])
        run_rows(pick, cv_classifier(), "부분").to_csv(RESULTS / "agent_dev_part.csv", index=False, encoding="utf-8-sig")
    elif mode == "multi":
        multi()
    else:
        raise SystemExit(__doc__)
    log(f"# {mode} 끝 {time.strftime('%H:%M:%S')} | 이 작업 누적 ${llm.spent():.4f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
