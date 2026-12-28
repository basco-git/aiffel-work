"""전후 그래프를 같은 조건(시작 노드·반경 1·노드 상한·배치 씨앗)으로 그린다."""
import json
import sys
from pathlib import Path

from pyvis.network import Network

ROOT = Path(__file__).parent
CAP, SEED = 120, 7
STYLE = {"ACTED_IN": ("#9aa5b1", "출연"), "DIRECTED": ("#6b7785", "연출"), "SUPERVISED": ("#d9480f", "상사(감독)"), "PEER_OF": ("#1971c2", "동료"), "VOUCHED": ("#ae3ec9", "추천·발탁 등 인연"), "PLAYED_ROLE": ("#0c8599", "맡은 역할"), "HAS_GENDER": ("#868e96", "성별"), "IN_AGE_GROUP": ("#e64980", "나이대"), "DREW": ("#e8590c", "흥행"), "WON_AWARD": ("#f08c00", "수상")}
NODE = {"Person": "#f2b705", "Film": "#74b816", "Work": "#74b816", "RoleType": "#3bc9db", "Gender": "#adb5bd", "AgeGroup": "#faa2c1", "HitTier": "#ff922b", "Award": "#ffd43b"}


def neighborhood(edges, center):
    es = [e for e in edges if center in (e["h"], e["t"]) and e["r"] in STYLE]
    keep = sorted({e["t"] if e["h"] == center else e["h"] for e in es})[:CAP - 1]
    return [e for e in es if (e["t"] if e["h"] == center else e["h"]) in keep]


def to_html(edges, center, height="640px"):
    net = Network(height=height, width="100%", directed=True, cdn_resources="in_line", bgcolor="#ffffff", font_color="#222")
    net.set_options(json.dumps({"layout": {"randomSeed": SEED}, "physics": {"barnesHut": {"springLength": 150}, "stabilization": {"iterations": 200}},
                                "interaction": {"hover": True}}))
    for e in edges:
        for n, t in ((e["h"], e["h_type"]), (e["t"], e["t_type"])):
            net.add_node(n, label=n, color="#e03131" if n == center else NODE.get(t, "#ced4da"), size=26 if n == center else 13,
                         shape="dot" if t == "Person" else "square")
    for e in edges:
        color, name = STYLE.get(e["r"], ("#ced4da", e["r"]))
        p = e["props"]
        title = f"{e['h']} -{e['r']}({name})→ {e['t']}"
        if "count" in p:
            title += f"\n{p['count']}편: {', '.join(p['works'])}" + (f"\n친밀도 {p['closeness']}" if "closeness" in p else f"\n근거: {', '.join(p['cues'])}")
        elif "quotes" in p:
            title += f"\n{', '.join(p['kinds'])}: {p['quotes'][0]}"
        elif p.get("character"):
            title += f"\n배역: {p['character']}"
        net.add_edge(e["h"], e["t"], color=color, width=5 if "quotes" in p else min(1 + 2 * p.get("count", 0), 9), title=title, arrows="" if e["r"] == "PEER_OF" else "to")
    return net.generate_html()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    center = sys.argv[1] if len(sys.argv) > 1 else "고아성"
    (ROOT / "output").mkdir(exist_ok=True)
    for name in ("before", "schema", "after"):
        g = json.loads((ROOT / f"data/graph/{name}.json").read_text(encoding="utf-8"))
        es = neighborhood(g["edges"], center)
        (ROOT / f"output/graph_{name}.html").write_text(to_html(es, center), encoding="utf-8")
        cnt = {}
        for e in es:
            cnt[e["r"]] = cnt.get(e["r"], 0) + 1
        print(name, center, "노드", len({n for e in es for n in (e["h"], e["t"])}), "관계", len(es), cnt)


if __name__ == "__main__":
    main()
