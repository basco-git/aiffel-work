"""1단계 소스 점검: 후보 소스를 실제로 받아 보고 채택 여부 판단 자료를 남긴다.

각 후보마다 robots.txt 허용 여부, 응답 코드, 받은 크기, 최근 항목 수, 요약 길이 예시를 기록한다.
결과는 docs/source_check.csv(BOM 포함)에 저장한다.
"""
from __future__ import annotations

import csv
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import feedparser
import requests

UA = "local-llm-news-bot/0.1 (+educational newsletter project)"
HEADERS = {"User-Agent": UA}
NOW = datetime.now(timezone.utc)

# (구분, 이름, 주소, 형식)
CANDIDATES = [
    # 소식 소스
    ("소식", "GitHub Releases - ollama", "https://api.github.com/repos/ollama/ollama/releases?per_page=10", "github"),
    ("소식", "GitHub Releases - llama.cpp", "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10", "github"),
    ("소식", "GitHub Releases - vllm", "https://api.github.com/repos/vllm-project/vllm/releases?per_page=10", "github"),
    ("소식", "GitHub Releases - mlx-lm", "https://api.github.com/repos/ml-explore/mlx-lm/releases?per_page=10", "github"),
    ("소식", "Hugging Face 모델 API(최신 인기)", "https://huggingface.co/api/models?sort=trendingScore&limit=50&full=false", "hf"),
    ("소식", "Reddit r/LocalLLaMA RSS", "https://www.reddit.com/r/LocalLLaMA/.rss", "rss"),
    ("소식", "Hacker News 검색 API", "https://hn.algolia.com/api/v1/search_by_date?query=llm%20local&tags=story&hitsPerPage=50", "hn"),
    ("소식", "GeekNews RSS", "https://news.hada.io/rss/news", "rss"),
    ("소식", "Ollama 블로그", "https://ollama.com/blog", "html"),
    ("소식", "Simon Willison 블로그 RSS", "https://simonwillison.net/atom/everything/", "rss"),
    # 성능평가(리더보드) 소스 — 사용자 제공 목록
    ("성능평가", "Arena(arena.ai)", "https://arena.ai/", "html"),
    ("성능평가", "LMArena 리더보드", "https://lmarena.ai/leaderboard", "html"),
    ("성능평가", "Artificial Analysis 리더보드", "https://artificialanalysis.ai/ko/leaderboards/models", "html"),
    ("성능평가", "llmleaderboard.com", "https://llmleaderboard.com/", "html"),
    ("성능평가", "OpenRouter 순위", "https://openrouter.ai/ko/rankings", "html"),
    ("성능평가", "OpenRouter 모델 API", "https://openrouter.ai/api/v1/models", "json"),
    ("성능평가", "Aider 리더보드 페이지", "https://aider.chat/docs/leaderboards/", "html"),
    ("성능평가", "Aider 리더보드 원본 데이터(YAML)", "https://raw.githubusercontent.com/Aider-AI/aider/main/aider/website/_data/polyglot_leaderboard.yml", "text"),
    ("성능평가", "LiveBench", "https://livebench.ai/", "html"),
    ("성능평가", "Open LLM Leaderboard(HF Space)", "https://huggingface.co/spaces/open-llm-leaderboard/open_llm_leaderboard", "html"),
    ("성능평가", "Open LLM Leaderboard 데이터셋 API", "https://datasets-server.huggingface.co/rows?dataset=open-llm-leaderboard%2Fcontents&config=default&split=train&offset=0&length=5", "json"),
    ("성능평가", "BigCode 리더보드(HF Space)", "https://huggingface.co/spaces/bigcode/bigcode-models-leaderboard", "html"),
    ("성능평가", "Vellum 리더보드", "https://www.vellum.ai/llm-leaderboard", "html"),
]

_robots_cache: dict[str, RobotFileParser | None] = {}


def robots_allowed(url: str) -> str:
    """robots.txt 기준 허용 여부. 받지 못하면 '확인불가'."""
    parts = urlparse(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots_cache:
        rp = RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers=HEADERS, timeout=15)
            if r.status_code == 200:
                rp.parse(r.text.splitlines())
                _robots_cache[base] = rp
            elif r.status_code in (404, 410):
                _robots_cache[base] = None  # 파일 없음 = 제한 없음
            else:
                _robots_cache[base] = "error"  # type: ignore[assignment]
        except requests.RequestException:
            _robots_cache[base] = "error"  # type: ignore[assignment]
    rp = _robots_cache[base]
    if rp is None:
        return "허용(robots.txt 없음)"
    if rp == "error":
        return "확인불가"
    return "허용" if rp.can_fetch(UA, url) else "차단"


def parse_dt(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def inspect(kind: str, resp: requests.Response) -> tuple[int, int, str]:
    """(전체 항목 수, 최근 72시간 항목 수, 요약 예시)"""
    recent_cut = NOW - timedelta(hours=72)
    if kind == "github":
        items = resp.json()
        recent = [i for i in items if (d := parse_dt(i.get("published_at"))) and d >= recent_cut]
        sample = (items[0].get("name") or "") + " | " + (items[0].get("body") or "")[:150] if items else ""
        return len(items), len(recent), sample
    if kind == "hf":
        items = resp.json()
        recent = [i for i in items if (d := parse_dt(i.get("createdAt"))) and d >= recent_cut]
        sample = json.dumps({k: items[0].get(k) for k in ("id", "pipeline_tag", "likes", "createdAt", "tags")}, ensure_ascii=False)[:200] if items else ""
        return len(items), len(recent), sample
    if kind == "hn":
        items = resp.json().get("hits", [])
        recent = [i for i in items if (d := parse_dt(i.get("created_at"))) and d >= recent_cut]
        sample = (items[0].get("title") or "") + " | " + (items[0].get("url") or "") if items else ""
        return len(items), len(recent), sample
    if kind == "rss":
        feed = feedparser.parse(resp.content)
        items = feed.entries
        recent = []
        for e in items:
            t = e.get("published_parsed") or e.get("updated_parsed")
            if t and datetime(*t[:6], tzinfo=timezone.utc) >= recent_cut:
                recent.append(e)
        sample = (items[0].get("title", "") + " | " + items[0].get("summary", "")[:150]) if items else ""
        return len(items), len(recent), sample
    if kind == "json":
        data = resp.json()
        rows = data.get("data") or data.get("rows") or []
        return len(rows), -1, json.dumps(rows[0], ensure_ascii=False)[:200] if rows else ""
    # html/text: 본문 글자 수만 본다(자바스크립트로 그리는 페이지는 거의 비어 있음)
    text = resp.text
    return -1, -1, f"HTML/텍스트 {len(text):,}자, 앞부분: {' '.join(text[:150].split())}"


def main() -> int:
    out_dir = Path(__file__).parent / "docs"
    out_dir.mkdir(exist_ok=True)
    rows = []
    for group, name, url, kind in CANDIDATES:
        robots = robots_allowed(url)
        row = {"구분": group, "소스": name, "주소": url, "robots": robots}
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            row["응답코드"] = resp.status_code
            row["크기(바이트)"] = len(resp.content)
            if resp.ok:
                total, recent, sample = inspect(kind, resp)
                row.update({"항목수": total, "최근72시간": recent, "예시": sample.replace("\n", " ")})
            else:
                row.update({"항목수": "", "최근72시간": "", "예시": resp.text[:120].replace("\n", " ")})
        except Exception as exc:  # 점검용이므로 모든 오류를 기록하고 계속한다
            row.update({"응답코드": "오류", "크기(바이트)": "", "항목수": "", "최근72시간": "", "예시": type(exc).__name__ + ": " + str(exc)[:120]})
        rows.append(row)
        print(f"[{group}] {name}: {row['응답코드']} robots={robots} 항목={row.get('항목수')} 최근={row.get('최근72시간')}")
        time.sleep(0.5)
    with open(out_dir / "source_check.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n저장: {out_dir / 'source_check.csv'} (점검 시각 {NOW:%Y-%m-%d %H:%M} UTC)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
