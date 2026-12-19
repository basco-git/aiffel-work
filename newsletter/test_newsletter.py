import ast
import io
from contextlib import redirect_stdout
from pathlib import Path
import unittest
from unittest.mock import patch

import newsletter


def publication(index=0, source="매일노동뉴스", long=False):
    return {
        "headline": f"기사 {index}" + ("😀한" * 500 if long else ""),
        "summary": "노동 정책" if not long else "😀요약" * 3000,
        "why": "노사관계에 의미" if not long else "😀의미" * 1000,
        "source": source, "published_at": "2026-12-19", "url": f"https://example.org/{index}",
    }


class NewsletterTests(unittest.TestCase):
    def test_source_colors_are_distinct_and_unknown_has_fallback(self):
        sources = list(newsletter.SOURCE_COLORS)
        embeds = newsletter.build_embeds([publication(i, source) for i, source in enumerate(sources)])
        self.assertEqual(len(set(item["color"] for item in embeds)), len(sources))
        self.assertEqual(newsletter.build_embeds([publication(source="unknown")])[0]["color"], 0x7F8C8D)

    def test_headers_list_all_published_headlines(self):
        articles = [publication(i) for i in range(5)]
        messages = newsletter.build_messages(articles)
        content = "\n".join(message.get("content", "") for message in messages)
        for article in articles:
            self.assertIn(article["headline"], content)
        self.assertIn("오늘의 기사 5건", content)

    def test_all_discord_limits_even_for_long_emoji_text(self):
        articles = [publication(i, long=True) for i in range(23)]
        messages = newsletter.build_messages(articles)
        self.assertGreater(len(messages), 1)
        embeds = []
        for message in messages:
            self.assertLessEqual(newsletter._text_length(message.get("content", "")), 2000)
            self.assertLessEqual(len(message["embeds"]), 10)
            self.assertLessEqual(sum(newsletter._embed_length(embed) for embed in message["embeds"]), 6000)
            self.assertEqual(message["allowed_mentions"], {"parse": []})
            embeds.extend(message["embeds"])
        self.assertEqual(len(embeds), len(articles))
        for embed in embeds:
            self.assertLessEqual(newsletter._text_length(embed["title"]), 256)
            self.assertLessEqual(newsletter._text_length(embed["description"]), 4096)
            self.assertLessEqual(newsletter._text_length(embed["fields"][0]["value"]), 1024)
            self.assertNotIn("\ufffd", str(embed))

    def test_ten_embed_limit_even_for_short_text(self):
        messages = newsletter.build_messages([publication(i) for i in range(21)])
        self.assertEqual([len(message["embeds"]) for message in messages], [10, 10, 1])
        self.assertEqual(newsletter.build_messages([]), [])

    def test_single_file_has_no_duplicate_top_level_functions_or_local_imports(self):
        tree = ast.parse(Path(newsletter.__file__).read_text(encoding="utf-8"))
        names = [node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        self.assertEqual(len(names), len(set(names)))
        imports = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        self.assertFalse({"newsletter_graph", "daily_papers", "labor_api", "rss_check"}.intersection(imports))

    def test_main_prints_run_logs_and_run_uses_fresh_state(self):
        with patch.object(newsletter.graph, "invoke", return_value={"log": ["test log"]}) as invoke:
            self.assertEqual(newsletter.run()["log"], ["test log"])
        self.assertEqual(invoke.call_args.args[0]["reports"], [])
        with patch.object(newsletter, "run", return_value={"log": ["first", "second"]}) as run:
            output = io.StringIO()
            with redirect_stdout(output):
                newsletter.main([])
        run.assert_called_once()
        self.assertEqual(output.getvalue(), "first\nsecond\n")
