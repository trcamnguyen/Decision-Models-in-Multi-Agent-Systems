"""Build prediction points without exposing the target to the workflow."""
import hashlib
import json
import random
import subprocess
from dataclasses import dataclass
from pathlib import Path

REV = "faf754671f5b850e1b4d1ff870db37a6a2480df6"
HF = "12e8158b7628c168f07e8f31fbbe3445e99f44cf"
MINILM = "4ca70771034acceecb2e72475f72050fcdde4ddc"
L3_HASH = "29542493a302915303d5d67f868282ddda46fa15ba059a4bcf38c6687be29d55"
MODEL_HASH = "cf1e4e2d420c664973037c3c73125d7a8fc69952495093ef8f50596f8943a433"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


@dataclass(frozen=True)
class Point:
    key: str
    episode: str
    level: int
    history: list
    schemas: tuple
    target: dict

    def public(self, catalog):
        return dict(history=self.history, tools=[catalog[self.level][n] for n in self.schemas],
                    mode={1: "given descriptions", 2: "tool search", 3: "multi-step tool search"}[self.level])


def points(episode, level, rows):
    schemas = ("ToolSearcher",)
    if level == 1:
        schemas = tuple(sorted({r["api_name"] for r in rows if r["role"] == "API"}))
    history = []
    for i, row in enumerate(rows):
        if row["role"] == "API":
            yield Point(f"{episode}-{i:03}", episode, level, history.copy(), schemas, row)
            history.append(dict(role="API", name=row["api_name"], arguments=row["param_dict"],
                                output=row["result"]["output"]))
        else:
            history.append(dict(role=row["role"], text=row["text"]))


def build(root: Path):
    git = ["git", "-C", str(root / "upstream")]
    if subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip() != REV:
        raise ValueError("Wrong API-Bank revision")
    if subprocess.check_output(git + ["status", "--porcelain", "--", "api-bank"]):
        raise ValueError("Modified API-Bank checkout")
    samples = root / "upstream/api-bank/lv1-lv2-samples"
    eligible = []
    for f in sorted(samples.glob("*/*.jsonl"), key=lambda p: p.as_posix()):
        rows = list(map(json.loads, f.read_text(encoding="utf-8").splitlines()))
        names = {r["api_name"] for r in rows if r["role"] == "API"}
        if names and names.isdisjoint({"Dictionary", "Translate"}):
            level = int(f.parent.name[6])
            eligible.append((level, f.relative_to(samples).as_posix(), rows))
    selected = random.Random(42).sample(eligible, 100)
    level3 = root / "level-3.json"
    if digest(level3.read_bytes()) != L3_HASH:
        raise ValueError("Wrong Level 3 data")
    for i, doc in enumerate(read(level3)):
        rows = [dict(role="User", text=doc["requirement"])]
        rows.extend(dict(role="API", api_name=a["api_name"], param_dict=a["input"],
                         result=a["output"]) for a in doc["apis"])
        selected.append((3, f"level-3.json#{i}", rows))

    manifest = dict(seed=42, revision=REV, hf=HF, minilm=MINILM, eligible_l12=len(eligible), episodes=[])
    all_points = []
    for i, (level, source, rows) in enumerate(selected):
        episode = f"L{level}-{i:03}"
        batch = list(points(episode, level, rows))
        manifest["episodes"].append(dict(id=episode, source=source, points=len(batch),
                                         sha256=digest(json.dumps(rows, sort_keys=True).encode())))
        all_points.extend(batch)
    if len(selected) != 150 or len({p.key for p in all_points}) != 447:
        raise ValueError("Sample drift")
    return manifest, all_points


def smoke(batch):
    first = {}
    return [p for p in batch if first.setdefault(p.level, p.episode) == p.episode]
