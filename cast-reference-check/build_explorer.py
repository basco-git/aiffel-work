"""그래프 세 벌의 모든 노드와 관계를 담은 탐색 페이지(explorer/index.html)를 만든다. 서버 없이 파일 하나로 열린다."""
import json
from pathlib import Path

import pyvis

ROOT = Path(__file__).parent


def pack(name, status):
    g = json.loads((ROOT / f"data/graph/{name}.json").read_text(encoding="utf-8"))
    ids, nodes, words, wid = {}, [], [], {}

    def node(n, t):
        if (n, t) not in ids:
            ids[(n, t)] = len(nodes)
            w = g["works"].get(n, {}) if t == "Work" else {}
            note = " ".join(str(x) for x in (w.get("year"), w.get("kind")) if x) if w else ("사망 기록: " + status[n] if t == "Person" and "사망" in status.get(n, "") else "")
            nodes.append([n, t, note])
        return ids[(n, t)]

    def word(w):
        if w not in wid:
            wid[w] = len(words)
            words.append(w)
        return wid[w]

    edges = []
    for e in g["edges"]:
        p = {k: v for k, v in e["props"].items() if v not in (None, "", [])}
        if isinstance(p.get("works"), list):
            p["w"] = [word(x) for x in p.pop("works")]
        edges.append([node(e["h"], e["h_type"]), e["r"], node(e["t"], e["t_type"]), p, ", ".join(filter(None, e["sources"]))])
    return dict(n=nodes, e=edges, w=words)


def main():
    status = json.loads((ROOT / "data/status.json").read_text(encoding="utf-8"))
    status.update({n: x["생존"] for n, x in json.loads((ROOT / "data/kobis_people.json").read_text(encoding="utf-8")).items()})
    data = {n: pack(n, status) for n in ("after", "schema", "before")}
    vis = (Path(pyvis.__file__).parent / "lib/vis-9.1.2/vis-network.min.js").read_text(encoding="utf-8")
    safe = lambda s: s.replace("</", "<\\/")
    html = (ROOT / "explorer/template.html").read_text(encoding="utf-8")
    html = html.replace("/*VIS*/", vis.replace("</script", "<\\/script"))   # 라이브러리 코드의 다른 "</"를 바꾸면 정규식이 깨진다
    html = html.replace("/*DATA*/", safe(json.dumps(data, ensure_ascii=False, separators=(",", ":"))))
    (ROOT / "explorer/index.html").write_text(html, encoding="utf-8")
    print({k: (len(v["n"]), len(v["e"])) for k, v in data.items()}, f"{len(html.encode()) / 1e6:.1f}MB")


if __name__ == "__main__":
    main()
