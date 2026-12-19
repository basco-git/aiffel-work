"""미국 정부 Federal Register의 노동부·NLRB 규정 및 공고 조회.

공식 문서: https://www.federalregister.gov/developers/documentation/api/v1
"""

from datetime import date, datetime, timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo

import requests

from rss_check import plain_text


FEDERAL_REGISTER_URL = "https://www.federalregister.gov/api/v1/documents.json"
SOURCE_NAME = "Federal Register (미국 노동부·NLRB)"


def from_federal_register(hours: float = 72, *, now: datetime | None = None) -> list[dict]:
    """발행일만 제공되므로 기간과 겹치는 미국 동부 날짜의 후보를 반환한다.

    published_at은 실제 API 발행일(YYYY-MM-DD)이다. 시각을 임의로 만들지 않는다.
    abstract가 없는 문서는 빈 summary를 반환한다. 오류는 호출자에게 전달한다.
    """
    if isinstance(hours, bool) or not isinstance(hours, (int, float)):
        raise ValueError("hours는 0 이상의 유한한 숫자여야 합니다.")
    if not isfinite(hours) or hours < 0:
        raise ValueError("hours는 0 이상의 유한한 숫자여야 합니다.")
    now = now if now is not None else datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now에는 시간대 정보가 필요합니다.")
    local_now = now.astimezone(ZoneInfo("America/New_York"))
    cutoff = (now - timedelta(hours=hours)).astimezone(ZoneInfo("America/New_York")).date()
    day = cutoff
    articles = {}
    while day <= local_now.date():
        page = 1
        while True:
            response = requests.get(
                FEDERAL_REGISTER_URL,
                params={
                    "conditions[agencies][]": ["labor-department", "national-labor-relations-board"],
                    "conditions[publication_date][gte]": day.isoformat(),
                    "conditions[publication_date][lte]": day.isoformat(),
                    "fields[]": ["title", "html_url", "abstract", "publication_date", "document_number"],
                    "order": "newest", "per_page": 1000, "page": page,
                },
                timeout=(5, 25),
                headers={"User-Agent": "NewsletterLaborCollector/1.0"},
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Federal Register API 응답 형식이 올바르지 않습니다.")
            count = payload.get("count")
            # 휴일 등 결과가 없으면 API는 results/total_pages를 생략한다.
            if type(count) is int and count == 0:
                break
            if not isinstance(payload.get("results"), list):
                raise ValueError("Federal Register API 응답 형식이 올바르지 않습니다.")
            total_pages = payload.get("total_pages")
            if (type(count) is not int or count < 0 or type(total_pages) is not int
                    or total_pages < 0):
                raise ValueError("Federal Register 페이지 정보가 올바르지 않습니다.")
            if count > 2000 or total_pages > 2:
                raise ValueError(f"{day}: 공식 검색 접근 한도 2,000건 초과; 결과를 생략하지 않고 중단합니다.")
            for document in payload["results"]:
                if not isinstance(document, dict):
                    continue
                title = document.get("title")
                url = document.get("html_url")
                raw_date = document.get("publication_date")
                if not all(isinstance(value, str) and value.strip()
                           for value in (title, url, raw_date)):
                    continue
                try:
                    published = date.fromisoformat(raw_date)
                except ValueError:
                    continue
                if not cutoff <= published <= local_now.date():
                    continue
                abstract = document.get("abstract")
                articles.setdefault(url, {
                    "source": SOURCE_NAME,
                    "title": plain_text(title),
                    "url": url,
                    "published_at": published.isoformat(),
                    "summary": plain_text(abstract) if isinstance(abstract, str) else "",
                })
            if page >= total_pages:
                break
            page += 1
        day += timedelta(days=1)
    return sorted(articles.values(), key=lambda article: article["published_at"], reverse=True)
