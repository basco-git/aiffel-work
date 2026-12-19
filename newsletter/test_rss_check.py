import unittest
from datetime import datetime
from unittest.mock import patch

import requests

from rss_check import KST, check_sources, inspect_feed, plain_text, publication_time


def rss(items):
    body = "".join(
        f"<item><title>노동법 기사</title>{date}"
        f"<description><![CDATA[{summary}]]></description></item>"
        for date, summary in items
    )
    return f'<rss version="2.0"><channel><title>테스트</title>{body}</channel></rss>'.encode()


class RSSCheckTests(unittest.TestCase):
    def test_window_boundaries_missing_dates_and_summary_lengths(self):
        content = rss([
            ("<pubDate>2026-12-12 12:00:00</pubDate>", "<p>노동 법</p>"),
            ("<pubDate>2026-12-12 11:59:59</pubDate>", "과거"),
            ("<pubDate>2026-12-19 12:00:00</pubDate>", ""),
            ("<pubDate>2026-12-19 12:00:01</pubDate>", "미래"),
            ("", "날짜 없음"),
            ("<pubDate>invalid</pubDate>", "잘못된 날짜"),
        ])
        result = inspect_feed(content, now=datetime(2026, 12, 19, 12, tzinfo=KST))
        self.assertTrue(result["has_recent"])
        self.assertEqual(result["recent_count"], 2)
        self.assertEqual(result["unknown_date_count"], 2)
        self.assertEqual(result["future_date_count"], 1)
        self.assertEqual(result["articles"][0]["summary_chars"], 0)
        self.assertEqual(result["articles"][1]["summary_chars"], 4)
        self.assertEqual(result["articles"][1]["summary_chars_without_spaces"], 3)

    def test_timezone_and_html(self):
        instant = publication_time({"published": "Sat, 19 Dec 2026 03:00:00 GMT"})
        self.assertEqual(instant, datetime(2026, 12, 19, 12, tzinfo=KST))
        self.assertEqual(plain_text("<p>노동&nbsp; 법</p><script>숨김</script>"), "노동 법")

    def test_unknown_is_not_no_recent_articles(self):
        now = datetime(2026, 12, 19, tzinfo=KST)
        self.assertIsNone(inspect_feed(rss([("", "")]), now=now)["has_recent"])
        self.assertFalse(inspect_feed(rss([]), now=now)["has_recent"])

    def test_html_error_page_is_rejected(self):
        with self.assertRaises(ValueError):
            inspect_feed(b"<html>Unavailable</html>", now=datetime.now(KST))

    def test_failed_source_does_not_stop_other_sources(self):
        with patch("rss_check.requests.get") as get:
            good = unittest.mock.Mock(content=rss([]))
            get.side_effect = [requests.Timeout("timeout"), good, good]
            results = check_sources()
        self.assertEqual(len(results), 3)
        self.assertIsNone(results[0]["has_recent"])
        self.assertIsNotNone(results[0]["error"])
        self.assertIsNone(results[1]["error"])


if __name__ == "__main__":
    unittest.main()
