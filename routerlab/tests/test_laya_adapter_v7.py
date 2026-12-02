from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from routerlab.config import DecisionModelConfig, ProtocolConfig
from routerlab.contracts import ROUTER_ACTIONS
from routerlab.decision_models import (
    DecisionRequestV7,
    LayaAdapterV7,
    build_decision_adapter,
    resolve_decision_model,
)
from routerlab.laya_render import WordCountRenderer
from routerlab.router_errors import RouterInputTruncated, RouterTransportError
from routerlab.router_view import build_router_view

from test_router_view import long_code, source


REVISION = "989e28febe5886389496fe13a8036c62b2a20ae0"
LEGAL = ("coder", "logic_reviewer", "edge_case_analyst", "repair_agent", "STOP")


class FakeAgent:
    def __init__(self, *, truncated=False, fallback=False, probabilities=None):
        self.calls = []
        self.truncated = truncated
        self.fallback = fallback
        self.cpu_fallback_count = 0
        self.probabilities = probabilities or {
            "coder": 0.1, "logic_reviewer": 0.2, "edge_case_analyst": 0.1,
            "repair_agent": 0.5, "STOP": 0.1,
        }

    def predict(self, state, questions, **kwargs):
        self.calls.append((state, questions, kwargs))
        if self.fallback:
            self.cpu_fallback_count += 1
        return {
            "answers": {
                "next_action": {
                    "type": "choice",
                    "choice": "repair_agent",
                    "answer_confidence": 0.5,
                    "probabilities": self.probabilities,
                }
            },
            "usage": {"input_tokens": 400, "truncated": self.truncated},
        }


def model():
    return resolve_decision_model(
        DecisionModelConfig(name="laya", provider="local", revision=REVISION, context_limit=1024)
    )


def view(renderer, **overrides):
    return build_router_view(
        source(**overrides), legal_actions=LEGAL, option_style="short", renderer=renderer
    )


class LayaAdapterV7Tests(unittest.TestCase):
    def test_budgets_are_passed_explicitly_and_view_is_the_state(self):
        renderer = WordCountRenderer()
        agent = FakeAgent()
        adapter = LayaAdapterV7(model(), agent=agent, renderer=renderer, max_len=1024, head_max_len=256)
        request = DecisionRequestV7.from_view(view(renderer))
        decision = adapter.decide_v7(request)
        state, questions, kwargs = agent.calls[0]
        self.assertEqual(kwargs, {"max_len": 1024, "head_max_len": 256})
        self.assertEqual(state, request.view)
        self.assertEqual(list(questions["next_action"]["criteria"]), list(LEGAL))
        self.assertEqual(decision.choice, "repair_agent")
        self.assertEqual(decision.metadata["laya_render"]["state_tokens_dropped"], 0)

    def test_truncated_input_never_reaches_predict(self):
        built = view(WordCountRenderer())
        small = WordCountRenderer(max_len=120)  # the same view no longer fits
        agent = FakeAgent()
        adapter = LayaAdapterV7(model(), agent=agent, renderer=small)
        with self.assertRaises(RouterInputTruncated):
            adapter.decide_v7(DecisionRequestV7.from_view(built))
        self.assertEqual(agent.calls, [])

    def test_cut_options_never_reach_predict(self):
        renderer = WordCountRenderer(head_max_len=60)
        agent = FakeAgent()
        adapter = LayaAdapterV7(model(), agent=agent, renderer=renderer)
        request = DecisionRequestV7(
            view="state", legal_actions=LEGAL, question="q " * 50,
            options={a: "x" for a in LEGAL},
        )
        with self.assertRaises(RouterInputTruncated):
            adapter.decide_v7(request)
        self.assertEqual(agent.calls, [])

    def test_hash_mismatch_never_reaches_predict(self):
        renderer = WordCountRenderer()
        agent = FakeAgent()
        adapter = LayaAdapterV7(model(), agent=agent, renderer=renderer)
        built = view(renderer)
        request = DecisionRequestV7(
            view=built.text + " tampered", legal_actions=built.legal_actions,
            question=built.question, options=dict(built.options),
            expected_input_hash=built.rendered_input_hash,
            hash_method=built.token_count_method,
        )
        with self.assertRaises(RouterInputTruncated):
            adapter.decide_v7(request)
        self.assertEqual(agent.calls, [])

    def test_usage_truncated_is_an_error(self):
        renderer = WordCountRenderer()
        adapter = LayaAdapterV7(model(), agent=FakeAgent(truncated=True), renderer=renderer)
        with self.assertRaises(RouterInputTruncated):
            adapter.decide_v7(DecisionRequestV7.from_view(view(renderer)))

    def test_hidden_cpu_fallback_is_an_error(self):
        renderer = WordCountRenderer()
        adapter = LayaAdapterV7(model(), agent=FakeAgent(fallback=True), renderer=renderer)
        with self.assertRaises(RouterTransportError):
            adapter.decide_v7(DecisionRequestV7.from_view(view(renderer)))

    def test_v6_payload_is_rejected(self):
        adapter = LayaAdapterV7(model(), agent=FakeAgent(), renderer=WordCountRenderer())
        with self.assertRaises(RuntimeError):
            adapter.decide({"task_id": "x"})

    def test_factory_selects_v7_adapter_only_for_v7(self):
        config = DecisionModelConfig(name="laya", provider="local", revision=REVISION, context_limit=1024)
        _, v7 = build_decision_adapter(
            config, agent=FakeAgent(), protocol=ProtocolConfig(version="v7"),
            laya_renderer=WordCountRenderer(),
        )
        self.assertIsInstance(v7, LayaAdapterV7)
        self.assertEqual((v7.max_len, v7.head_max_len), (1024, 256))
        _, v6 = build_decision_adapter(config, agent=FakeAgent(), protocol=ProtocolConfig(version="v6"))
        self.assertNotIsInstance(v6, LayaAdapterV7)
        small = DecisionModelConfig(name="laya", provider="local", revision=REVISION, context_limit=512)
        with self.assertRaises(ValueError):
            build_decision_adapter(small, agent=FakeAgent(), protocol=ProtocolConfig(version="v7"))


def _laya_tokenizer_available() -> bool:
    try:
        import laya  # noqa: F401
        from routerlab.laya_render import require_laya_sdk

        require_laya_sdk()
    except Exception:
        return False
    return os.getenv("HF_HUB_OFFLINE") == "1" or bool(os.getenv("HF_HOME"))


@unittest.skipUnless(
    _laya_tokenizer_available(),
    "needs laya==0.4.37 and the cached Laya tokenizer (set HF_HOME and HF_HUB_OFFLINE=1)",
)
class LayaTokenizerIntegrationTests(unittest.TestCase):
    """Real Laya tokenizer, no weights and no inference."""

    @classmethod
    def setUpClass(cls):
        from routerlab.laya_render import (
            LAYA_GAUGE_CHECKPOINT,
            LAYA_GAUGE_REVISION,
            LayaRenderer,
        )

        try:
            cls.renderer = LayaRenderer.from_pretrained(
                LAYA_GAUGE_CHECKPOINT, revision=LAYA_GAUGE_REVISION,
                max_len=1024, head_max_len=256,
            )
        except Exception as exc:  # cache missing
            raise unittest.SkipTest(f"Laya tokenizer not cached: {exc}")

    def test_short_options_fit_the_documented_token_limits(self):
        from routerlab.capabilities import (
            QUESTION_INSTRUCTIONS_SHORT,
            ROUTER_OPTION_DESCRIPTIONS_SHORT,
            SHORT_DESCRIPTION_MAX_LAYA_TOKENS,
            SHORT_QUESTION_MAX_LAYA_TOKENS,
        )

        for action, text in ROUTER_OPTION_DESCRIPTIONS_SHORT.items():
            self.assertLessEqual(self.renderer.count(text), SHORT_DESCRIPTION_MAX_LAYA_TOKENS, action)
        self.assertLessEqual(self.renderer.count(QUESTION_INSTRUCTIONS_SHORT), SHORT_QUESTION_MAX_LAYA_TOKENS)

    def test_measured_states_render_without_any_truncation(self):
        states = json.loads(
            (Path(__file__).resolve().parents[1] / "verification" / "laya_input_states.json")
            .read_text(encoding="utf-8")
        )["states"]
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        import measure_laya_input as measure

        for spec in states:
            with self.subTest(state=spec["name"]):
                result = measure.measure_v7(spec, self.renderer)
                self.assertNotIn("error_category", result)
                self.assertEqual(result["state_tokens_dropped"], 0)
                self.assertFalse(result["option_truncated"])
                self.assertFalse(result["instruction_truncated"])
                self.assertEqual(result["options_distinct"], len(result["legal_actions"]))

    def test_large_code_is_excerpted_to_fit(self):
        built = build_router_view(
            source(code=long_code(800)), legal_actions=ROUTER_ACTIONS,
            option_style="short", renderer=self.renderer,
        )
        self.assertLessEqual(built.measurement["total_len"], 1024)
        self.assertEqual(built.measurement["state_tokens_dropped"], 0)
        self.assertIn("CODE_EXCERPT_INCOMPLETE", built.text)


if __name__ == "__main__":
    unittest.main()
