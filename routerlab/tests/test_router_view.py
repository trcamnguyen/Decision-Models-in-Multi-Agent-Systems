from __future__ import annotations

import json
import unittest

from routerlab.capabilities import (
    QUESTION_INSTRUCTIONS_SHORT,
    ROUTER_OPTION_DESCRIPTIONS_SHORT,
    SHORT_DESCRIPTION_MAX_WORDS,
    router_option_descriptions,
)
from routerlab.contracts import ROUTER_ACTIONS
from routerlab.laya_render import WordCountRenderer
from routerlab.router_errors import RouterInputOverflow, RouterInputTruncated
from routerlab.router_view import (
    MARKERS,
    RouterViewSource,
    build_router_view,
    excerpt,
)


def source(**overrides) -> RouterViewSource:
    values = dict(
        task_prompt="Write f that returns one.",
        entry_point="f",
        remaining_steps=5,
        max_steps=7,
        remaining_base_executions=18,
        max_base_executions=20,
        code="def f():\n    return 0\n",
        code_version=1,
        base_feedback={
            "status": "fail",
            "passed": False,
            "passed_tests": 0,
            "total_tests": 1,
            "failure_kind": "assertion",
            "summary": "Base Tests: fail; 0/1 passed",
            "code_version": 1,
        },
        latest_generation_failure=None,
        findings=({"source": "logic_reviewer", "claim": "returns 0 instead of 1"},),
        findings_based_on_code_version=1,
        events=({"event": "base_execution", "status": "fail", "code_version": 1},),
    )
    values.update(overrides)
    return RouterViewSource(**values)


def long_code(lines: int) -> str:
    return "def f():\n" + "".join(f"    x{i} = {i} + {i}\n" for i in range(lines)) + "    return 1\n"


class RouterViewTests(unittest.TestCase):
    def test_short_descriptions_are_short_and_start_differently(self):
        firsts = set()
        for action, text in ROUTER_OPTION_DESCRIPTIONS_SHORT.items():
            self.assertLessEqual(len(text.split()), SHORT_DESCRIPTION_MAX_WORDS, action)
            firsts.add(text.split()[0])
        self.assertEqual(len(firsts), len(ROUTER_ACTIONS))
        self.assertEqual(tuple(ROUTER_OPTION_DESCRIPTIONS_SHORT), ROUTER_ACTIONS)

    def test_option_descriptions_follow_requested_order_and_style(self):
        short = router_option_descriptions("short", ("coder", "STOP"))
        self.assertEqual(list(short), ["coder", "STOP"])
        full = router_option_descriptions("full", ("coder",))
        self.assertIn("Cost", full["coder"])
        with self.assertRaises(ValueError):
            router_option_descriptions("short", ("unknown",))

    def test_small_state_is_rendered_whole_and_canonical(self):
        view = build_router_view(
            source(), legal_actions=ROUTER_ACTIONS, option_style="short",
            renderer=WordCountRenderer(),
        )
        first_line = view.text.split("\ncode:\n")[0]
        mandatory = json.loads(first_line)
        self.assertEqual(first_line, json.dumps(mandatory, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
        self.assertEqual(mandatory["budget"]["remaining_steps"], 5)
        self.assertTrue(mandatory["code_exists"])
        self.assertNotIn("agent_profiles", view.text)
        self.assertNotIn("sha256", view.text)
        self.assertEqual(view.question, QUESTION_INSTRUCTIONS_SHORT)
        for marker in MARKERS.values():
            self.assertNotIn(marker, view.text)
        self.assertEqual(sum(view.dropped_tokens.values()), 0)
        self.assertEqual(view.measurement["state_tokens_dropped"], 0)

    def test_mandatory_part_is_never_cut_and_markers_appear(self):
        renderer = WordCountRenderer(max_len=500)
        view = build_router_view(
            source(code=long_code(400), events=tuple(
                {"event": "role_result", "role": "coder", "status": f"s{i}"} for i in range(50)
            )),
            legal_actions=ROUTER_ACTIONS, option_style="short", renderer=renderer,
        )
        self.assertIn(MARKERS["code"], view.text)
        self.assertIn(MARKERS["events"], view.text)
        self.assertIn('"remaining_steps":5', view.text)
        self.assertIn("Base Tests: fail; 0/1 passed", view.text)
        self.assertLessEqual(view.measurement["total_len"], 500)
        self.assertEqual(view.measurement["state_tokens_dropped"], 0)
        self.assertGreater(view.dropped_tokens["code"], 0)
        # code keeps a prefix and a suffix around the marker
        code_block = view.text.split("\ncode:\n", 1)[1].split("\nfindings:\n", 1)[0]
        self.assertTrue(code_block.startswith("def f():"))
        self.assertIn("return 1", code_block)
        # newest events are kept
        self.assertIn("s49", view.text)
        self.assertNotIn('"s0"', view.text)

    def test_budget_split_and_refill(self):
        renderer = WordCountRenderer(max_len=400)
        empty = build_router_view(
            source(code="", findings=(), events=()), legal_actions=ROUTER_ACTIONS,
            option_style="short", renderer=renderer,
        )
        remaining = 400 - empty.measurement["total_len"]
        # All three fields want more than their share: split is ~65/25/10.
        big = build_router_view(
            source(
                code=long_code(300),
                findings=tuple({"source": "logic_reviewer", "claim": f"claim {i} " * 5} for i in range(80)),
                events=tuple({"event": "e", "status": f"s{i}"} for i in range(80)),
            ),
            legal_actions=ROUTER_ACTIONS, option_style="short", renderer=renderer,
        )
        after = big.field_tokens_after
        self.assertLessEqual(after["code"], int(remaining * 0.65))
        self.assertLessEqual(after["findings"], int(remaining * 0.25))
        self.assertGreater(after["code"], after["findings"])
        self.assertGreater(after["findings"], after["events"])
        self.assertTrue(all(big.excerpted.values()))
        # Short findings and events: their unused share goes to code.
        refilled = build_router_view(
            source(code=long_code(300), findings=(), events=()),
            legal_actions=ROUTER_ACTIONS, option_style="short", renderer=renderer,
        )
        self.assertGreater(refilled.field_tokens_after["code"], int(remaining * 0.65))

    def test_overflow_of_mandatory_part_raises(self):
        with self.assertRaises(RouterInputOverflow):
            build_router_view(
                source(task_prompt="word " * 2000), legal_actions=ROUTER_ACTIONS,
                option_style="short", renderer=WordCountRenderer(max_len=300),
            )

    def test_truncated_options_raise(self):
        with self.assertRaises(RouterInputTruncated):
            build_router_view(
                source(), legal_actions=ROUTER_ACTIONS, option_style="full",
                renderer=WordCountRenderer(head_max_len=100),
            )

    def test_long_summary_is_cut_with_marker(self):
        view = build_router_view(
            source(base_feedback={"status": "fail", "passed": False, "summary": "error " * 300}),
            legal_actions=ROUTER_ACTIONS, option_style="short", renderer=WordCountRenderer(),
        )
        summary = view.mandatory["latest_base_feedback"]["summary"]
        self.assertTrue(summary.endswith(MARKERS["summary"]))
        self.assertLessEqual(WordCountRenderer().count(summary), 96)

    def test_excerpt_returns_empty_when_marker_does_not_fit(self):
        count = WordCountRenderer().count
        self.assertEqual(excerpt("a b c d e f", 0, count, "code"), "")
        self.assertEqual(excerpt("a b", 10, count, "code"), "a b")


if __name__ == "__main__":
    unittest.main()
