"""자동으로 가리지 못한 감독·주연이 그래프의 같은 이름과 같은 사람인지 위키백과 문서로 확인해 name_rules.json에 적는다.

한 사람의 문서에 KOBIS 영화와 그래프의 기존 작품이 함께 적혀 있으면 같은 사람이다. 확인되지 않으면 따로 넣는다.
잘못 합치면 함께 일한 적 없는 사람에게 평판을 묻게 되지만, 나뉘면 일부 이력이 떨어져 있을 뿐이다.
"""
import json
import re
import sys

import build_graph as B
import collect_dramas as D


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rules, g = B.load("name_rules.json"), B.load("graph/after.json")
    left = next(x["확인필요"] for x in g["log"] if x["처리"] == "KOBIS 출연진 추가")
    works = {}
    for e in g["edges"]:
        if e["r"] in ("ACTED_IN", "DIRECTED"):
            works.setdefault(e["h"], set()).add(re.sub(r"\s*\(.*", "", e["t"]))
    kinds = ("", " (영화 감독)", " (감독)", " (배우)", " (영화감독)", " (연출가)")
    pages = D.fetch(sorted({x["이름"] + k for x in left for k in kinds}))
    squash = lambda s: re.sub(r"[\s:：,]", "", s)
    same, other = rules.setdefault("KOBIS_같은_사람", {}), rules.setdefault("KOBIS_다른_사람", [])
    for x in left:
        hit = [(n, pages[t]["title"], w) for k in kinds if (t := x["이름"] + k) in pages for n in x["후보"] for w in works.get(n, ())
               if len(w) > 1 and squash(w) in squash(pages[t]["text"]) and squash(re.sub(r"\s*\(.*", "", x["작품"])) in squash(pages[t]["text"])]
        if len({n for n, _, _ in hit}) == 1:
            same[hit[0][0]] = dict(코드=x["코드"], 근거=f"위키백과 '{hit[0][1]}' 문서에 《{hit[0][2]}》와 《{x['작품']}》가 함께 있음")
        else:
            other.append(x["코드"])
        print("같은 사람" if len({n for n, _, _ in hit}) == 1 else "따로", x["이름"], x["작품"], hit[:1], flush=True)
    rules["KOBIS_다른_사람"] = sorted(set(other))
    (B.DATA / "name_rules.json").write_text(json.dumps(rules, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
