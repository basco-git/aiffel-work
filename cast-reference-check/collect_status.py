"""그래프에 나오는 사람의 생존 여부를 위키백과 분류('○○○○년 사망', '살아있는 사람')로 확인한다.

이미 사망한 사람에게 평판을 물으라고 답하지 않기 위해서다. 확인할 수 없으면 '미확인'으로 남긴다.
"""
import json
import re
import sys

import build_graph as B
import collect_dramas as C


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    g = B.load("graph/after.json")
    people = B.People(B.load("person_links.json"))
    names = {n for e in g["edges"] if e["r"] in ("SUPERVISED", "PEER_OF") for n in (e["h"], e["t"])}
    page = {n: n if "(" in n else people.main(n) for n in names}
    titles = sorted({p for p in page.values() if p})
    cats = {}
    for i in range(0, len(titles), 50):
        q = dict(action="query", titles="|".join(titles[i:i + 50]), prop="categories", cllimit="max", format="json", formatversion=2, redirects=1)
        cont = {}
        while True:
            r = C.call({**q, **cont})
            for p in r["query"]["pages"]:
                cats.setdefault(p["title"], []).extend(c["title"] for c in p.get("categories", []))
            if "continue" not in r:
                break
            cont = r["continue"]
        print(f"{min(i + 50, len(titles))}/{len(titles)}명", flush=True)
    out = {}
    for n, p in sorted(page.items()):
        c = " ".join(cats.get(p, []))
        m = re.search(r"((?:19|20)\d\d)년 사망", c)
        out[n] = f"{m[1]}년 사망" if m else "생존" if "살아있는 사람" in c else "미확인"
    (B.DATA / "status.json").write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print({k: sum(v.endswith(k) for v in out.values()) for k in ("생존", "사망", "미확인")})


if __name__ == "__main__":
    main()
