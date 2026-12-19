"""Regression checks for the public, paired ETP tables."""
import csv
import importlib.util
from pathlib import Path

import pytest

REPORT = Path(__file__).resolve().parents[1] / 'reports/apibank'
spec = importlib.util.spec_from_file_location('apibank_stats', REPORT/'analyze.py')
stats = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stats)


def test_matched_counts():
    data = stats.load()
    assert [sum(t[m]['etp'] for t in data.values()) for m in stats.MODES] == [138,141,158,166,177]
    assert len({t['fixed']['family'] for t in data.values()}) == 73
    assert sum(t['jev']['review'] for t in data.values()) == 84
    assert sum(t['jev']['revise'] for t in data.values()) == 77
    assert sum(t['single30']['actions']>10 for t in data.values()) == 6


def test_paired_inference():
    data = stats.load()
    with (REPORT/'comparisons.csv').open(encoding='utf8') as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 6
    for r,ref in zip(stats.analyze(data),rows,strict=True):
        assert (r['method'],r['baseline']) == (ref['method'],ref['baseline'])
        for k in ('wins','losses','ties','p','family_p','low_pp','high_pp','delta_pp'):
            assert r[k] == pytest.approx(float(ref[k]))
        if r['primary']:
            assert r['holm_p'] == pytest.approx(float(ref['holm_p']))
            assert r['holm_family_p'] == pytest.approx(float(ref['holm_family_p']))


def test_ties_and_holm():
    assert stats.sign_flip([0,0]) == 1
    assert stats.sign_flip([1,1,1]) == .25
    assert stats.holm([.02,.01,.8,.02]) == pytest.approx([.06,.04,.8,.06])
