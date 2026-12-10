"""Only executed inside the offline evaluation container."""
import importlib.metadata
import json
import os
from pathlib import Path
import shutil


def main(input_dir="/input", private_path="/private/mbpp_plus.jsonl", output_dir="/output", work_dir="/tmp"):
    """Defaults are the Docker layout; the Modal CPU scorer (pool selection) passes its own paths."""
    input_dir, output_dir, work_dir = Path(input_dir), Path(output_dir), Path(work_dir)
    if importlib.metadata.version("evalplus") != "0.3.1":
        raise RuntimeError("EvalPlus version mismatch")
    # CLI requires samples for every problem. Supply a byte-preserving row subset of frozen IDs.
    # The reference/oracle/test execution remains the original EvalPlus implementation.
    samples = [json.loads(line) for line in (input_dir / "samples.jsonl").read_text().splitlines()]
    ids = {sample["task_id"] for sample in samples}
    rows = [line for line in Path(private_path).read_text().splitlines()
            if json.loads(line)["task_id"] in ids]
    if {json.loads(row)["task_id"] for row in rows} != ids:
        raise RuntimeError("Missing evaluation tasks")
    (work_dir / "subset.jsonl").write_text("\n".join(rows) + "\n")
    os.environ["MBPP_OVERRIDE_PATH"] = str(work_dir / "subset.jsonl")
    # The adapter mounts /output on disk in a per-attempt temporary directory.
    # EvalPlus's reference-output pickle can exceed the bounded /tmp tmpfs.
    os.environ["XDG_CACHE_HOME"] = str(output_dir / ".evalplus-cache")
    shutil.copyfile(input_dir / "samples.jsonl", work_dir / "samples.jsonl")
    from evalplus.evaluate import evaluate
    evaluate(dataset="mbpp", samples=str(work_dir / "samples.jsonl"), parallel=1, base_only=False,
             test_details=False, version="v0.2.0")
    shutil.copyfile(work_dir / "samples_eval_results.json", output_dir / "results.json")


if __name__ == "__main__":
    main()
