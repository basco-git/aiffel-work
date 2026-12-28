"""더빙 성우·화면해설 목록에만 나오는 이름을 모은다(data/dub_casts.json). 함께 촬영한 사람이 아니므로 출연에서 뺀다."""
import json
import re
import sys

import build_graph as B
import collect_dramas as D
import wiki_parse as W

DUB = re.compile(r"(일본|한국|중국|영어|한국어|일본어)(판|어판)? ?성우|더빙|화면해설")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    acted = [x for x in B.load("raw/triples.json") if x["r"] == "ACTED_IN"]
    out = {}
    for src, page in D.fetch(sorted({x["source"] for x in acted})).items():
        text = page["text"]
        bodies = [b for title, b in W.sections(text) if DUB.search(title)]
        for b in bodies:
            text = text.replace(b, "")
        squash = lambda s: re.sub(r"\s", "", s)
        names = sorted({x["h"] for x in acted if x["source"] == src and any(squash(x["h"]) in squash(b) for b in bodies) and squash(x["h"]) not in squash(text)})
        if names:
            out[src] = names
            print(src, len(names), names)
    (B.DATA / "dub_casts.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
