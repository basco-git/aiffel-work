"""실험 8: v2에서 문장 하나에 맞춘 두 줄을 매뉴얼 기준으로 고친 v5, 그리고 추론 강도(high) 비교. 제출하지 않는다.

- 반품 회수·수거 일정: 매뉴얼 1.2의 3순위, 5.4(접수 절차)에 따라 RETURN_REFUND
- 구매 전 출고·도착 시점: 매뉴얼 4.3, 4.4에 따라 SHIPPING
같은 설정도 실행마다 오답이 9~11건으로 흔들리므로 3회씩 돌려 평균으로 비교한다.
판단 기준(실행 전에 정함): 3회 평균 오답 8건 이하이면 채택 후보.
"""
import time

import pandas as pd

import router as R
from exp_cv import data, folds
from prompts import GUIDE_V2

MODEL = "gpt-6-luna"


def swap(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


GUIDE_V5 = swap(GUIDE_V2, '  "오늘 사면 언제 받나요"처럼 구매를 전제로 한 문의, 세트에서', "  세트에서")
GUIDE_V5 = swap(GUIDE_V5, "택배 기사 방문 시각, 반품 회수 기사가 언제 오는지.",
                "택배 기사 방문 시각,\n  주문 전에 묻는 출고 마감·도착 시점.")
GUIDE_V5 = swap(GUIDE_V5, "교환품 발송·도착,", "교환품 발송·도착, 반품 수거·회수 일정과 변경, 검품 대기,")


def make(guide, examples, effort, run):
    """실행 회차별로 캐시를 따로 두고, effort가 있으면 추론 강도를 지정한다."""
    clf = R.make_llm_classifier(guide, examples, model=MODEL, tag=f"v5run{run}{effort or ''}")
    if not effort:
        return clf
    system = guide + "\n\n[예시]\n" + "\n".join(f"- {q} → {r}" for q, r in examples) + "\n"
    cache = R._load_cache(clf.cache_name)

    def classify(q):
        if q not in cache:
            d = R.client.responses.parse(
                model=MODEL, reasoning={"effort": effort}, text_format=R.RouteDecision,
                input=[{"role": "system", "content": system}, {"role": "user", "content": f"고객 문의: {q}"}],
            ).output_parsed
            cache[q] = {"key": q, "route": d.route, "confidence": d.confidence, "reason": d.reason}
            R._append_cache(clf.cache_name, cache[q])
        return cache[q]
    return classify


def run_cv(name, guide, effort, run):
    t = time.time()
    parts = []
    for tr, te in folds:
        ex = [(q, r) for q, r in data.iloc[tr][["question", "route"]].values]
        parts.append(R.evaluate(make(guide, ex, effort, run), data.iloc[te], "", verbose=False))
    res = pd.concat(parts).sort_index()
    miss = (res.pred != res.route)
    print(f"[{name} {run}회차] 오답 {miss.sum()}  macro F1 {R.macro_f1(res):.3f}  "
          f"정답문의 오답 {(miss & (res.source == 'inquiries')).sum()}  어려운문의 오답 {(miss & (res.source == 'hard')).sum()}  "
          f"({time.time() - t:.0f}초)", flush=True)
    return res


if __name__ == "__main__":
    base = pd.read_csv(R.CACHE_DIR / "cvpred_gpt6_v2.csv").set_index("question")
    for name, guide, effort in [("v5", GUIDE_V5, None), ("v2+추론 high", GUIDE_V2, "high"), ("v5+추론 high", GUIDE_V5, "high")]:
        runs = [run_cv(name, guide, effort, i) for i in (1, 2, 3)]
        wrong = sum((r.pred != r.route).astype(int) for r in runs)
        print(f"  → {name} 평균 오답 {wrong.sum() / 3:.1f}")
        for i, n in wrong.items():
            q, route = data.at[i, "question"], data.at[i, "route"]
            b = base.at[q, "pred"] != route
            if n or b:
                print(f"     {n}/3 오답  (v2 {'X' if b else 'O'})  정답 {route:13s} 답 {[r.at[i, 'pred'] for r in runs]}  {q}")
        print(flush=True)
