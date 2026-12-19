import json
import unittest
from unittest.mock import Mock, patch

import newsletter


def publication():
    return {
        "headline": "노동 정책 변화", "summary": "한" * 500, "why": "글" * 500,
        "source": "매일노동뉴스", "url": "https://www.labortoday.co.kr/news/one",
        "image_url": "https://cdn.example.org/old-cover.jpg",
    }


class ShortCardTests(unittest.TestCase):
    def test_new_title_and_sender_name(self):
        message = newsletter.build_messages([publication()])[0]
        self.assertIn("데일리 워크 & 세이프티 (Daily Work & Safety)", message["content"])
        self.assertNotIn("오늘의 노사관계 브리핑", message["content"])
        self.assertEqual(newsletter.DISCORD_SENDER_NAME, "로동뉴우스")

    def test_card_has_no_images_and_short_sections(self):
        embed = newsletter.build_embeds([publication()])[0]
        self.assertNotIn("image", embed)
        self.assertNotIn("thumbnail", embed)
        body = embed["description"].split("\n", 1)[1]
        self.assertLessEqual(newsletter._text_length(body), 140)
        self.assertLessEqual(newsletter._text_length(embed["fields"][0]["value"]), 80)
        self.assertIn("🔗 원문 보기", str(embed))

    def test_publish_never_fetches_pages_and_ignores_legacy_image_metadata(self):
        public = publication()
        item = {
            **public, "draft": {"headline": public["headline"], "summary": public["summary"],
                                "why_it_matters": public["why"]},
        }
        with patch.dict("os.environ", {"DRY_RUN": "0"}):
            with patch.object(newsletter.requests, "get") as get:
                with patch.object(newsletter, "send") as send:
                    result = newsletter.publish({"verified": [item]})
        get.assert_not_called()
        self.assertNotIn("old-cover.jpg", str(send.call_args.args[0]))
        self.assertEqual(result["published_count"], 1)

    def test_draft_requests_brevity_and_shortens_before_verification(self):
        generated = {"headline": "노동 정책", "summary": "가" * 500, "why_it_matters": "나" * 500}
        response = Mock(json=Mock(return_value={"choices": [{
            "message": {"content": json.dumps(generated)},
        }]}))
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
            with patch.object(newsletter.requests, "post", return_value=response) as post:
                shortened = newsletter.draft("원제목", "받은 요약")
        prompt = post.call_args.kwargs["json"]["messages"][0]["content"]
        self.assertIn("140자", prompt)
        self.assertIn("80자", prompt)
        self.assertLessEqual(newsletter._text_length(shortened["summary"]), 140)
        self.assertLessEqual(newsletter._text_length(shortened["why_it_matters"]), 80)
        item = {"source_summary": "받은 요약", "source_title": "원제목", "draft": shortened}
        with patch.object(newsletter, "judge_draft", return_value={"passed": True, "reasons": []}) as judge:
            newsletter.verify({"reports": [item]})
        self.assertEqual(judge.call_args.args[2:], (shortened["summary"], shortened["why_it_matters"]))
