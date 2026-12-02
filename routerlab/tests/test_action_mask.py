from __future__ import annotations

import math
import unittest

from routerlab.action_mask import MaskView, is_canonical_subset, legal_actions
from routerlab.contracts import ROUTER_ACTIONS
from routerlab.router_errors import RouterDistributionInvalid
from routerlab.routers import validate_distribution


ALL = ROUTER_ACTIONS
NO_CODE = ("coder", "logic_reviewer", "edge_case_analyst")
NO_BASE = ("logic_reviewer", "edge_case_analyst", "STOP")


class ActionMaskTests(unittest.TestCase):
    CASES = [
        # code_exists, remaining_steps, within_wall_time, can_run_base, stop_requires_candidate, expected
        ("no code", False, 7, True, True, True, NO_CODE),
        ("code, steps left", True, 3, True, True, True, ALL),
        ("code, last step", True, 1, True, True, True, ALL),
        ("code, no Base run left", True, 3, True, False, True, NO_BASE),
        ("no code, no Base run left", False, 3, True, False, True, ("logic_reviewer", "edge_case_analyst")),
        ("no steps", True, 0, True, True, True, ()),
        ("no steps, no code", False, 0, True, True, True, ()),
        ("wall time exhausted", True, 3, False, True, True, ()),
        ("STOP allowed before code when configured", False, 7, True, True, False,
         ("coder", "logic_reviewer", "edge_case_analyst", "STOP")),
    ]

    def test_rule_table(self):
        for name, code, steps, wall, base, stop_rule, expected in self.CASES:
            with self.subTest(case=name):
                result = legal_actions(
                    MaskView(code_exists=code, remaining_steps=steps,
                             within_wall_time=wall, can_run_base=base),
                    stop_requires_candidate=stop_rule,
                )
                self.assertEqual(result, expected)
                if result:
                    self.assertTrue(is_canonical_subset(result))

    def test_canonical_subset(self):
        self.assertTrue(is_canonical_subset(("coder", "STOP")))
        self.assertFalse(is_canonical_subset(("STOP", "coder")))
        self.assertFalse(is_canonical_subset(()))
        self.assertFalse(is_canonical_subset(("coder", "coder")))
        self.assertFalse(is_canonical_subset(("coder", "unknown")))


class DistributionValidationTests(unittest.TestCase):
    legal = ("coder", "logic_reviewer", "STOP")

    def test_valid_distribution_is_kept_unchanged(self):
        value = {"coder": 0.3333, "logic_reviewer": 0.3333, "STOP": 0.3334}
        self.assertEqual(validate_distribution(value, self.legal), value)

    def test_missing_probabilities_stay_null(self):
        self.assertIsNone(validate_distribution(None, self.legal))

    def test_rounding_tolerance(self):
        validate_distribution({"coder": 0.3333, "logic_reviewer": 0.3333, "STOP": 0.3331}, self.legal)
        with self.assertRaises(RouterDistributionInvalid):
            validate_distribution({"coder": 0.333, "logic_reviewer": 0.333, "STOP": 0.333}, self.legal)

    def test_invalid_distributions(self):
        bad = [
            {"coder": 0.5, "logic_reviewer": 0.5},
            {"coder": 0.5, "logic_reviewer": 0.5, "STOP": 0.0, "repair_agent": 0.0},
            {"coder": math.nan, "logic_reviewer": 0.5, "STOP": 0.5},
            {"coder": -0.1, "logic_reviewer": 0.6, "STOP": 0.5},
            {"coder": "x", "logic_reviewer": 0.5, "STOP": 0.5},
            {"coder": 0.6, "logic_reviewer": 0.6, "STOP": 0.6},
        ]
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(RouterDistributionInvalid):
                    validate_distribution(value, self.legal)


if __name__ == "__main__":
    unittest.main()
