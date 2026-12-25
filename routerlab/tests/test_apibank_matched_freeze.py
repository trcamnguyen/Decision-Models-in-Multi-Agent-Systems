"""Check baseline integrity without credentials, even on a checkout without logs."""
import pytest
import verify_apibank_single_matched as frozen


def test_matched_baseline_lock():
    lock = frozen.load(frozen.LOCK)
    assert lock["components"] == frozen.components()
    assert (lock["worker"],lock["actions"],lock["repeat_limit"]) == (frozen.shared.so.EXPERT,30,3)
    assert len(lock["traces"]) == 100
    assert lock["results"] == dict(coverage=79, finish=21, both=17, repeat=79, requests=465)


def test_matched_prompt_drift_rejected(monkeypatch):
    monkeypatch.setattr(frozen.shared, "SYSTEM", frozen.shared.SYSTEM+" changed")
    with pytest.raises(ValueError, match="source changed"):
        frozen.verify()


def test_matched_replay():
    if not frozen.RUN.exists():
        pytest.skip("Local Train-100 model responses are not installed")
    assert frozen.verify()["coverage"] == 79
