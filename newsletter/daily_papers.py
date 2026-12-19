"""공식 명세: https://huggingface.co/.well-known/openapi.json

GET /api/daily_papers?date=YYYY-MM-DD&p=0&limit=100
"""

from datetime import datetime, timedelta, timezone
from math import isfinite

import requests


API_URL = "https://huggingface.co/api/daily_papers"


def fetch_daily_papers(hours: float = 72, *, now: datetime | None = None) -> list[dict]:
    """최근 hours 시간에 소개되고 추천 10개 이상인 논문을 다섯 필드로 반환.

    submittedOnDailyAt이 일 단위이면 그대로 사용하며 실제 시각을 추정하지 않는다.
    HTTP/JSON 오류는 호출자에게 전달해 '논문 없음'과 구분한다.
    """
    if isinstance(hours, bool) or not isinstance(hours, (int, float)):
        raise ValueError("hours는 0 이상의 유한한 숫자여야 합니다.")
    if not isfinite(hours) or hours < 0:
        raise ValueError("hours는 0 이상의 유한한 숫자여야 합니다.")
    now = now if now is not None else datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now에는 시간대 정보가 필요합니다.")
    now = now.astimezone(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    day = cutoff.date()
    articles = {}
    while day <= now.date():
        page = 0
        while True:
            response = requests.get(
                API_URL,
                params={"date": day.isoformat(), "p": page, "limit": 100},
                timeout=(5, 25),
                headers={"User-Agent": "NewsletterDailyPapersCollector/1.0"},
            )
            response.raise_for_status()
            entries = response.json()
            if not isinstance(entries, list):
                raise ValueError("Daily Papers API 응답이 목록이 아닙니다.")
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                paper = entry.get("paper")
                if not isinstance(paper, dict):
                    continue
                votes = paper.get("upvotes", 0)
                if isinstance(votes, bool) or not isinstance(votes, (int, float)):
                    continue
                if not isfinite(votes) or votes < 10:
                    continue
                raw_time = paper.get("submittedOnDailyAt")
                if not isinstance(raw_time, str):
                    continue
                try:
                    introduced = datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if introduced.tzinfo is None or introduced.utcoffset() is None:
                    continue
                introduced = introduced.astimezone(timezone.utc)
                if not cutoff <= introduced <= now:
                    continue
                paper_id = paper.get("id")
                title = paper.get("title")
                abstract = paper.get("summary")
                if not all(isinstance(value, str) and value.strip()
                           for value in (paper_id, title, abstract)):
                    continue
                articles.setdefault(paper_id, {
                    "source": "Hugging Face Daily Papers",
                    "title": title,
                    "url": f"https://huggingface.co/papers/{paper_id}",
                    "published_at": introduced.isoformat(),
                    "summary": abstract,
                })
            if len(entries) < 100:
                break
            page += 1
        day += timedelta(days=1)
    return sorted(articles.values(), key=lambda article: article["published_at"], reverse=True)
