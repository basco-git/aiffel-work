import unittest
from unittest.mock import Mock, patch

import requests

import newsletter


def html_response(html, status=200, headers=None):
    return Mock(status_code=status,
                headers=headers or {"Content-Type": "text/html; charset=utf-8"},
                iter_content=Mock(return_value=iter([html.encode("utf-8")])))


class ArticleImageTests(unittest.TestCase):
    def test_rss_prefers_media_then_enclosure_then_summary_html(self):
        base = "https://www.labortoday.co.kr/news/article.html"
        for entry, expected in (
            ({"media_thumbnail": [{"url": "/cover.jpg"}]}, "https://www.labortoday.co.kr/cover.jpg"),
            ({"enclosures": [{"href": "https://cdn.example.org/photo.png", "type": "image/png"}]},
             "https://cdn.example.org/photo.png"),
            ({"summary": '<p>기사<img src="../cover.jpg"></p>'}, "https://www.labortoday.co.kr/cover.jpg"),
        ):
            with self.subTest(entry=entry):
                self.assertEqual(newsletter.rss_image(entry, base), expected)
        self.assertEqual(newsletter.rss_image({"links": [{"href": "/audio.mp3", "type": "audio/mpeg"}]}, base), "")

    def test_metadata_og_image_relative_url_and_response_closed(self):
        response = html_response('<meta property="og:image" content="/images/cover.jpg">')
        with patch.object(newsletter.requests, "get", return_value=response) as get:
            image = newsletter.fetch_article_image("https://www.labortoday.co.kr/news/one")
        self.assertEqual(image, "https://www.labortoday.co.kr/images/cover.jpg")
        self.assertEqual(get.call_args.kwargs["timeout"], (3, 8))
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        response.close.assert_called_once()

    def test_twitter_image_fallback(self):
        with patch.object(newsletter.requests, "get", return_value=html_response(
            '<meta name="twitter:image" content="https://cdn.example.org/a.png">'
        )):
            self.assertEqual(newsletter.fetch_article_image("https://huggingface.co/papers/one"),
                             "https://cdn.example.org/a.png")

    def test_unknown_hosts_and_private_images_are_rejected(self):
        with patch.object(newsletter.requests, "get") as get:
            for url in ("http://127.0.0.1/a", "https://example.org/a", "https://federalregister.gov.evil.org/a"):
                self.assertEqual(newsletter.fetch_article_image(url), "")
        get.assert_not_called()
        for url in ("file:///private/image.png", "http://localhost/a", "http://10.0.0.1/a",
                    "http://[::1]/a", "https://user@example.org/a", "https://a.local/image.png"):
            self.assertEqual(newsletter._image_url(url), "")

    def test_redirect_to_private_or_unknown_host_is_not_followed(self):
        response = html_response("", status=302, headers={"Location": "http://127.0.0.1/private"})
        with patch.object(newsletter.requests, "get", return_value=response) as get:
            self.assertEqual(newsletter.fetch_article_image("https://www.laborplus.co.kr/news/one"), "")
        get.assert_called_once()

    def test_missing_timeout_and_non_html_fall_back_to_text(self):
        for response in (html_response("<html>no image</html>"),
                         html_response("", headers={"Content-Type": "application/pdf"})):
            with patch.object(newsletter.requests, "get", return_value=response):
                self.assertEqual(newsletter.fetch_article_image("https://www.federalregister.gov/documents/one"), "")
        with patch.object(newsletter.requests, "get", side_effect=requests.Timeout("offline")):
            self.assertEqual(newsletter.fetch_article_image("https://www.labortoday.co.kr/news/one"), "")

    def test_large_html_read_is_bounded(self):
        response = html_response("")
        response.iter_content.return_value = iter([b"x" * 65536] * 50)
        with patch.object(newsletter.requests, "get", return_value=response):
            with patch.object(newsletter, "BeautifulSoup", return_value=Mock(find_all=Mock(return_value=[]))) as soup:
                newsletter.fetch_article_image("https://www.labortoday.co.kr/news/one")
        self.assertEqual(len(soup.call_args.args[0]), 524288)

    def test_image_embeds_and_prettified_header_respect_all_limits(self):
        article = {
            "headline": "노동 정책 변화", "summary": "기사 요약", "why": "중요한 의미",
            "source": "매일노동뉴스", "published_at": "2026-12-19",
            "url": "https://www.labortoday.co.kr/news/one", "image_url": "https://cdn.example.org/cover.jpg",
        }
        message = newsletter.build_messages([article])[0]
        self.assertIn("📰 **오늘의 노사관계 브리핑**", message["content"])
        self.assertIn("📌 **오늘의 헤드라인**", message["content"])
        embed = message["embeds"][0]
        self.assertEqual(embed["image"]["url"], article["image_url"])
        self.assertIn("📝 **핵심 요약**", embed["description"])
        self.assertEqual(embed["fields"][0]["name"], "💡 왜 중요한가요?")
        self.assertEqual(embed["fields"][1]["name"], "🔗 원문 보기")
        article.update({"headline": "😀" * 500, "summary": "한" * 10000, "why": "한" * 3000,
                        "source": "소" * 500, "url": "https://example.org/" + "a" * 900})
        embed = newsletter.build_embeds([article])[0]
        self.assertLessEqual(newsletter._embed_length(embed), 6000)

    def test_rss_image_survives_report_and_skips_page_fetch_at_publish(self):
        article = {
            "title": "노동 정책", "summary": "한" * newsletter.MIN_SUMMARY,
            "source": "매일노동뉴스", "url": "https://www.labortoday.co.kr/news/one",
            "image_url": "https://cdn.example.org/cover.jpg",
        }
        generated = {"headline": "노동 정책", "summary": "한국어 요약", "why_it_matters": "중요한 의미"}
        with patch.object(newsletter, "draft", return_value=generated):
            item = newsletter.report({"article": article, "selection_index": 0})["reports"][0]
        self.assertEqual(item["image_url"], article["image_url"])
        with patch.dict("os.environ", {"DRY_RUN": "0"}):
            with patch.object(newsletter, "fetch_article_image") as fetch:
                with patch.object(newsletter, "send") as send:
                    result = newsletter.publish({"verified": [item]})
        fetch.assert_not_called()
        self.assertEqual(send.call_args.args[0]["embeds"][0]["image"]["url"], article["image_url"])
        self.assertEqual(result["published_count"], 1)

    def test_dry_run_never_fetches_images_or_sends(self):
        with patch.dict("os.environ", {"DRY_RUN": "1"}):
            with patch.object(newsletter, "fetch_article_image") as fetch:
                with patch.object(newsletter, "send") as send:
                    newsletter.publish({"verified": [{"draft": {}}]})
        fetch.assert_not_called()
        send.assert_not_called()
