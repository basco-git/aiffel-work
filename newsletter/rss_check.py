"""노동 분야 3개 매체 RSS의 최근 7일 기사와 제공 요약 길이를 점검한다."""

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import feedparser
import requests
from bs4 import BeautifulSoup


KST = timezone(timedelta(hours=9))
SOURCES = (
    ("매일노동뉴스", "https://www.labortoday.co.kr/rss/allArticle.xml"),
    ("참여와혁신", "https://www.laborplus.co.kr/rss/allArticle.xml"),
    ("노동과세계", "https://worknworld.kctu.org/rss/allArticle.xml"),
)


def plain_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return " ".join(soup.get_text(separator=" ").split())


def publication_time(entry) -> datetime | None:
    raw = entry.get("published", "").strip()
    if not raw:
        return None
    try:
        value = datetime.fromisoformat(raw)
    except ValueError:
        try:
            value = parsedate_to_datetime(raw)
        except (TypeError, ValueError, OverflowError):
            return None
    # 이 세 국내 매체는 시간대 없는 YYYY-MM-DD HH:MM:SS도 제공한다.
    # feedparser의 UTC 추정값 대신 원문을 한국 시각으로 해석한다.
    if value.tzinfo is None:
        value = value.replace(tzinfo=KST)
    return value.astimezone(KST)


def inspect_feed(content: bytes, *, now: datetime) -> dict:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now에는 시간대 정보가 필요합니다.")
    feed = feedparser.parse(content)
    if not feed.version:
        raise ValueError("RSS/Atom 피드가 아닙니다(HTML 오류 페이지일 수 있습니다).")
    cutoff = now - timedelta(days=7)
    articles = []
    unknown_dates = 0
    future_dates = 0
    for entry in feed.entries:
        published = publication_time(entry)
        if published is None:
            unknown_dates += 1
            continue
        if published > now:
            future_dates += 1
            continue
        if published < cutoff:
            continue
        summary = plain_text(entry.get("summary", ""))
        articles.append({
            "title": plain_text(entry.get("title", "(제목 없음)")),
            "url": entry.get("link", ""),
            "published_at": published.isoformat(),
            "summary": summary,
            "summary_chars": len(summary),
            "summary_chars_without_spaces": len("".join(summary.split())),
        })
    articles.sort(key=lambda article: article["published_at"], reverse=True)
    return {
        "checked_at": now.astimezone(KST).isoformat(),
        "since": cutoff.astimezone(KST).isoformat(),
        "feed_entries": len(feed.entries),
        "has_recent": True if articles else (None if unknown_dates else False),
        "recent_count": len(articles),
        "unknown_date_count": unknown_dates,
        "future_date_count": future_dates,
        "parse_warning": str(feed.bozo_exception) if feed.bozo else None,
        "articles": articles,
    }


def check_sources(*, now: datetime | None = None) -> list[dict]:
    now = now if now is not None else datetime.now(KST)
    results = []
    for name, url in SOURCES:
        result = {"source": name, "feed_url": url}
        try:
            response = requests.get(
                url,
                timeout=(5, 25),
                headers={"User-Agent": "NewsletterRSSChecker/1.0"},
            )
            response.raise_for_status()
            result.update(inspect_feed(response.content, now=now))
            result["error"] = None
        except (requests.RequestException, ValueError) as exc:
            # 접속 실패를 '최근 글 없음'으로 잘못 보고하지 않는다.
            result.update(error=str(exc), has_recent=None, articles=[])
        results.append(result)
    return results


def main():
    results = check_sources()
    for result in results:
        print(f"\n[{result['source']}] {result['feed_url']}")
        if result["error"]:
            print(f"확인 실패: {result['error']}")
            continue
        status = {True: "있음", False: "없음", None: "판단 불가"}[result["has_recent"]]
        print(f"확인 기간(KST): {result['since']} ~ {result['checked_at']}")
        print(f"최근 7일 글: {status} / {result['recent_count']}건 "
              f"(RSS 수록 {result['feed_entries']}건 기준)")
        print(f"발행일 불명: {result['unknown_date_count']}건 / "
              f"미래 시각 제외: {result['future_date_count']}건")
        if result["parse_warning"]:
            print(f"RSS 파싱 경고: {result['parse_warning']}")
        for article in result["articles"]:
            print(f"- {article['published_at']} | {article['title']}")
            print(f"  요약 {article['summary_chars']}자(공백 포함), "
                  f"{article['summary_chars_without_spaces']}자(공백 제외)"
                  + (" / 요약 미제공" if not article["summary"] else ""))
            print(f"  {article['url']}")
    return results


if __name__ == "__main__":
    main()
