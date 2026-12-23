"""라우터 비교 실험 R1~R8 실행 (조정용 데이터).

사용법: python exp_router.py test | run | repeat | verify
  test   : 5건으로 모든 방식을 시험(결과 파일을 만들지 않음)
  run    : R1~R8 전체 1회
  repeat : 1회차 상위 두 방식을 2·3회차 캐시로 반복
  verify : 저장된 예측 파일에서 점수를 다시 계산해 로그·요약표와 비교
"""
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold

import router as R
from prompts import GUIDE_BASIC, GUIDE_DETAIL

RESULTS = R.ROOT / "results"
LOG = R.ROOT / "logs" / "router_dev.txt"
SUMMARY = RESULTS / "router_dev.csv"
NAMES = [f"R{i}" for i in range(1, 9)]


def log(line):
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def pmap(fn, n, warm=()):
    """warm에 준 번호를 먼저 하나씩 불러 프롬프트 캐시를 만든 뒤 나머지를 동시에 부른다."""
    out = [None] * n
    for i in warm:
        out[i] = fn(i)
    rest = [i for i in range(n) if out[i] is None]
    with ThreadPoolExecutor(8) as pool:
        for i, o in zip(rest, pool.map(fn, rest)):
            out[i] = o
    return out


class Runner:
    def __init__(self, data):
        self.data = data
        self.q = list(data["문의"])
        self.fold = [None] * len(data)   # 문의 번호 -> (겹 번호, 학습 겹 번호들)
        for k, (tr, te) in enumerate(StratifiedKFold(5, shuffle=True, random_state=42).split(data, data["정답 범주"])):
            for i in te:
                self.fold[i] = (k, list(tr))
        self.done = {}

    def pairs(self, idx):
        d = self.data.iloc[idx]
        return list(zip(d["문의"], d["정답 범주"]))

    def run(self, name, rnd, rows, base=None):
        """rows: 분류할 문의 번호. 돌려주는 값은 rows 순서의 결과 목록."""
        key = (name, rnd, tuple(rows))
        if key not in self.done:
            self.done[key] = self._run(name, rnd, rows, base)
        return self.done[key]

    def _run(self, name, rnd, rows, base):
        space, n = f"round{rnd}", len(rows)
        q = [self.q[i] for i in rows]
        if name == "R1":
            return [{**R.rule_classify(x), "recs": []} for x in q]
        if name in ("R2", "R3"):
            system = GUIDE_BASIC if name == "R2" else GUIDE_DETAIL
            return pmap(lambda j: R.llm_classify(space, system, q[j]), n, warm=[0])
        if name in ("R4", "R6"):
            systems = {}
            for k, tr in {self.fold[i][0]: self.fold[i][1] for i in rows}.items():
                if name == "R4":
                    d = self.data.iloc[tr]
                    tr = [i for c in R.CATS for i in d[d["정답 범주"] == c].sample(2, random_state=42).index]
                assert not any(self.fold[i][0] == k for i in tr), "채점 겹이 예시에 섞임"
                systems[k] = R.with_examples(GUIDE_DETAIL, self.pairs(tr))
            warm = list({self.fold[i][0]: j for j, i in enumerate(rows)}.values())
            return pmap(lambda j: R.llm_classify(space, systems[self.fold[rows[j]][0]], q[j]), n, warm=warm)
        if name == "R5":
            vec, erec = R.embed(self.q)

            def one(j):
                i = rows[j]
                k, tr = self.fold[i]
                sims = vec[tr] @ vec[i]
                near = [tr[t] for t in (-sims).argsort(kind="stable")[:8]]
                assert not any(self.fold[t][0] == k for t in near)
                out = R.llm_classify(space, R.with_examples(GUIDE_DETAIL, self.pairs(near)), q[j])
                out["recs"] = [erec] + out["recs"]
                return out

            return pmap(one, n)
        if name == "R7":
            return pmap(lambda j: R.issue_classify(space, q[j]), n, warm=[0])
        if name == "R8":
            a = self.run(base, rnd, rows)
            b = self.run("R7", rnd, rows)

            def one(j):
                x, y = a[j], b[j]
                extra = {"기준방식_답": x["pred"], "R7_답": y["pred"], "갈림": x["pred"] != y["pred"]}
                if x["pred"] == y["pred"]:
                    return {"pred": x["pred"], "conf": min(x["conf"], y["conf"]), "reason": "두 방식 일치",
                            "recs": x["recs"] + y["recs"], **extra}
                user = (f"직원 문의: {q[j]}\n두 분류기의 답이 다르다.\n"
                        f"분류기 A: {x['pred']} (확신도 {x['conf']:.2f}) 근거: {x['reason']}\n"
                        f"분류기 B: {y['pred']} (확신도 {y['conf']:.2f}) 근거: {y['reason']}\n"
                        f"분류기 B가 나눈 용건: {y['용건']}\n기준에 비추어 범주를 다시 판단한다.")
                out = R.llm_classify(space, GUIDE_DETAIL, q[j], user=user)
                out["recs"] = x["recs"] + y["recs"] + out["recs"]
                return {**out, **extra}

            return pmap(one, n)
        raise ValueError(name)


def score(gold, pred):
    return (accuracy_score(gold, pred),
            f1_score(gold, pred, labels=R.CATS, average="macro", zero_division=0))


def stats(outs):
    """이 방식이 쓴 요청(하위 방식 포함)을 중복 없이 센다. 캐시에서 읽은 것도 원래 비용으로 센다."""
    recs = list({r["key"]: r for o in outs for r in o["recs"]}.values())
    llm = [r for r in recs if not r.get("embedding")]
    emb = [r for r in recs if r.get("embedding")]
    return {"호출수": len(recs),
            "입력토큰": sum(r["in"] for r in llm), "캐시입력토큰": sum(r["hit"] for r in llm),
            "출력토큰": sum(r["out"] for r in llm), "임베딩토큰": sum(r["in"] for r in emb),
            "사용량없는호출": sum(1 for r in recs if r.get("usage_missing")),
            "비용USD": round(sum(r["usd"] for r in recs), 6),
            "응답모델": " ".join(sorted({r["model"] for r in recs}))}


def pred_path(name, rnd):
    return RESULTS / (f"pred_{name}.csv" if rnd == 1 else f"pred_{name}_{rnd}.csv")


def execute(runner, name, rnd, sha, base=None):
    data = runner.data
    started = time.time()
    outs = runner.run(name, rnd, range(len(data)), base)
    res = data.copy()
    res["예측"] = [o["pred"] for o in outs]
    res["확신도"] = [o["conf"] for o in outs]
    res["근거"] = [o["reason"] for o in outs]
    for col in ["용건수", "용건", "재확인", "대표_Decisions답", "대표_재확인", "대표_1위확률", "기준방식_답", "R7_답", "갈림"]:
        if col in outs[0]:
            res[col] = [o[col] for o in outs]
    RESULTS.mkdir(exist_ok=True)
    res.to_csv(pred_path(name, rnd), index=False, encoding="utf-8-sig")
    acc, f1 = score(res["정답 범주"], res["예측"])
    s = stats(outs)
    row = {"방식": name, "회차": rnd, "기준방식": base or "", "건수": len(res), "정확도": round(acc, 4),
           "macro_F1": round(f1, 4), "오답": int((res["예측"] != res["정답 범주"]).sum()), **s, "평가셋_sha256": sha}
    old = pd.read_csv(SUMMARY, encoding="utf-8-sig") if SUMMARY.exists() else pd.DataFrame(columns=list(row))
    old = old[~((old["방식"] == name) & (old["회차"] == rnd))]
    pd.concat([old, pd.DataFrame([row])] if len(old) else [pd.DataFrame([row])]).to_csv(
        SUMMARY, index=False, encoding="utf-8-sig")
    log(f"{name} {rnd}회차 | 건수 {len(res)} | 정확도 {acc:.4f} | macro F1 {f1:.4f} | 오답 {row['오답']} | "
        f"호출 {s['호출수']} | 비용 ${s['비용USD']:.4f} | 누적 ${R.spent:.4f} | 모델 {s['응답모델']} | "
        f"{time.time() - started:.0f}초" + (f" | 기준방식 {base}" if base else ""))
    return row


def verify():
    summary = pd.read_csv(SUMMARY, encoding="utf-8-sig")
    logged = {}
    for line in LOG.read_text(encoding="utf-8").splitlines():
        m = re.match(r"(R\d) (\d)회차 \| 건수 (\d+) \| 정확도 ([\d.]+) \| macro F1 ([\d.]+) \| 오답 (\d+)", line)
        if m:
            logged[(m[1], int(m[2]))] = (int(m[3]), m[4], m[5], int(m[6]))
    _, sha = R.load_dev()
    bad = 0
    for row in summary.to_dict("records"):
        name, rnd = row["방식"], row["회차"]
        p = pd.read_csv(pred_path(name, rnd), encoding="utf-8-sig")
        acc, f1 = score(p["정답 범주"], p["예측"])
        again = (len(p), f"{acc:.4f}", f"{f1:.4f}", int((p["정답 범주"] != p["예측"]).sum()))
        ok = again == logged.get((name, rnd)) and round(acc, 4) == row["정확도"] and round(f1, 4) == row["macro_F1"]
        bad += not ok
        print(f"{name} {rnd}회차 재계산 {again} {'일치' if ok else '불일치'}")
    print(f"불일치 {bad}건, 평가셋 해시 현재와 같음: {set(summary['평가셋_sha256']) == {sha}}")


def main(mode):
    if mode == "verify":
        return verify()
    data, sha = R.load_dev()
    runner = Runner(data)
    log(f"# {mode} 시작 {time.strftime('%Y-%m-%d %H:%M:%S')} | 조정용 {len(data)}건 | evalset sha256 {sha}")
    if mode == "test":
        for name in NAMES:
            outs = runner.run(name, 1, range(5), "R3" if name == "R8" else None)
            acc, _ = score(data["정답 범주"][:5], [o["pred"] for o in outs])
            s = stats(outs)
            log(f"시험 {name} | 5건 정확도 {acc:.2f} | 호출 {s['호출수']} | 비용 ${s['비용USD']:.5f} | "
                f"누적 ${R.spent:.4f} | 모델 {s['응답모델']}")
    elif mode == "run":
        rows = {name: execute(runner, name, 1, sha) for name in NAMES[:7]}
        base = max(NAMES[1:6], key=lambda n: (rows[n]["정확도"], rows[n]["macro_F1"]))
        log(f"# R8의 기준 방식: {base} (R2~R6 중 정확도, 같으면 macro F1 최고)")
        execute(runner, "R8", 1, sha, base)
    elif mode == "repeat":
        first = pd.read_csv(SUMMARY, encoding="utf-8-sig")
        first = first[first["회차"] == 1]
        assert set(first["평가셋_sha256"]) == {sha}, "1회차 이후 평가셋이 바뀜"
        top = first.sort_values(["정확도", "macro_F1"], ascending=False, kind="stable").head(2)
        log(f"# 반복 대상: {', '.join(top['방식'])}")
        for rnd in (2, 3):
            for row in top.to_dict("records"):
                base = row["기준방식"] if row["방식"] == "R8" else None
                execute(runner, row["방식"], rnd, sha, base)
    else:
        raise SystemExit(__doc__)
    log(f"# {mode} 끝 {time.strftime('%H:%M:%S')} | 누적 ${R.spent:.4f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
