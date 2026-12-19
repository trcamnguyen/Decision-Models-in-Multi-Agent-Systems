"""Bind audited results to the scorer, data, embeddings and exclusion policy."""
import json
from importlib.metadata import version
from pathlib import Path

from .data import digest, read
from .validated import VERSION


def fingerprint(root):
    here = Path(__file__).resolve().parent
    project = here.parents[2]
    files = [here / name for name in ("native.py", "validated.py", "gate.py", "data.py")]
    files.extend(project / name for name in (
        "manifests/apibank_jev_s42.json", "configs/apibank/quarantine.json",
        "scripts/validate_apibank.py", "scripts/check_apibank_legacy.py"))
    files.extend(sorted((root / "minilm").rglob("*.json")))
    files.extend([root / "minilm/vocab.txt", root / "minilm/model.safetensors"])
    files.extend(sorted((root / "nltk_data/tokenizers/punkt_tab/english").glob("*")))
    libraries = {k: version(k) for k in ("torch", "transformers", "sentence-transformers", "nltk",
                                          "numpy", "rank-bm25", "tokenizers")}
    return digest(json.dumps([libraries, [digest(f.read_bytes()) for f in files]], sort_keys=True).encode())


def require_validation(root, batch):
    report = root / "validation/report.json"
    if report.exists():
        r = read(report)
        if (r.get("version") == VERSION and r.get("fingerprint") == fingerprint(root)
                and r.get("retained_keys") == [p.key for p in batch] and len(batch) > 0
                and r.get("retained_replay") == r.get("reordered_typed_pass") == len(batch)
                and r.get("negative_tests", {}).get("wrong_name") == len(batch)
                and r.get("failures") == [] and r.get("false_accepts") == 0):
            return r["fingerprint"]
    raise RuntimeError("Missing, stale or failed scorer validation. Run scripts/validate_apibank.py.")
