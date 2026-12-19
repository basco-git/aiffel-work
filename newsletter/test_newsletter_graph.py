import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import newsletter_graph as workflow


class NewsletterGraphTests(unittest.TestCase):
    def setUp(self):
        # 그래프 구조 테스트에서는 RSS 네트워크에 접속하지 않는다.
        collect_patch = patch.object(
            workflow, "collect", return_value={"log": ["collect: 테스트 수집 완료."]}
        )
        collect_patch.start()
        self.addCleanup(collect_patch.stop)
        select_patch = patch.object(workflow, "select", return_value={
            "selected_articles": [{"title": "테스트 기사", "summary": "테스트"}],
            "log": ["select: 테스트 선정 완료."],
        })
        select_patch.start()
        self.addCleanup(select_patch.stop)
        report_patch = patch.object(workflow, "report", return_value={
            "reports": [], "log": ["report: 테스트 작성 완료."],
        })
        report_patch.start()
        self.addCleanup(report_patch.stop)

    def test_notebook_kernel_arguments_are_ignored(self):
        output = io.StringIO()
        with patch.dict("sys.modules", {"ipykernel": object()}):
            with patch("sys.argv", ["colab_kernel_launcher.py", "-f", "kernel.json"]):
                with redirect_stdout(output):
                    workflow.main()
        self.assertEqual(len(output.getvalue().splitlines()), 5)

    def test_explicit_diagram_option(self):
        output = io.StringIO()
        with redirect_stdout(output):
            workflow.main(["--diagram"])
        self.assertIn("collect", output.getvalue())
        self.assertIn("publish", output.getvalue())

    def test_nodes_append_one_log_each_in_order(self):
        initial = {"log": []}
        result = workflow.graph.invoke(initial)
        self.assertEqual(len(result["log"]), 5)
        self.assertEqual(
            [line.split("] ", 1)[1].split(":", 1)[0] for line in result["log"]],
            list(workflow.NODE_NAMES),
        )
        self.assertEqual(initial, {"log": []})

    def test_each_node_log_has_its_execution_start_time(self):
        start = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
        times = [start + timedelta(seconds=i) for i in range(5)]
        with patch.object(workflow, "datetime") as clock:
            clock.now.side_effect = times
            result = workflow.graph.invoke({"log": []})
        self.assertEqual(clock.now.call_count, 5)
        for line, instant, name in zip(result["log"], times, workflow.NODE_NAMES):
            stamp = instant.astimezone().isoformat(timespec="milliseconds")
            self.assertTrue(line.startswith(f"[{stamp}] {name}: "))

    def test_redefinition_changes_only_that_node_without_recompiling(self):
        compiled = workflow.graph
        before = compiled.invoke({"log": []})["log"]
        original = workflow.select

        def select(state: workflow.NewsletterState) -> dict:
            return {"selected_articles": [{"title": "테스트 기사"}],
                    "log": ["select: 새 선정 로직을 실행할 예정입니다."]}

        try:
            workflow.select = select
            after = compiled.invoke({"log": []})["log"]
            self.assertIs(workflow.graph, compiled)
            messages_before = [line.split("] ", 1)[1] for line in before]
            messages_after = [line.split("] ", 1)[1] for line in after]
            self.assertEqual(messages_after[1], "select: 새 선정 로직을 실행할 예정입니다.")
            self.assertEqual(
                messages_after[:1] + messages_after[2:],
                messages_before[:1] + messages_before[2:],
            )
        finally:
            workflow.select = original

    def test_existing_log_is_preserved(self):
        result = workflow.graph.invoke({"log": ["기존 기록"]})
        self.assertEqual(result["log"][0], "기존 기록")
        self.assertEqual(len(result["log"]), 6)

    def test_edges_are_exactly_the_requested_sequence(self):
        edges = workflow.graph.get_graph().edges
        self.assertEqual(
            {(edge.source, edge.target) for edge in edges},
            {
                ("__start__", "collect"),
                ("collect", "select"),
                ("select", "report"),
                ("select", "publish"),
                ("report", "verify"),
                ("verify", "publish"),
                ("publish", "__end__"),
            },
        )


if __name__ == "__main__":
    unittest.main()
