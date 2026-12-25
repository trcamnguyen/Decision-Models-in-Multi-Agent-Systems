"""Build a SkillOrchestra handbook from development traces only, with no paid calls."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

import apibank_dev100 as dev
from routerlab.apibank import skillorchestra as so
from routerlab.apibank.data import read, save, digest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "runs/apibank"
REPORT = ROOT / "reports/apibank_skillorchestra"
BOOK = REPORT / "handbook.json"
SOURCE = BASE / "dev100_nemotron_v1"
UPSTREAM = ROOT.parent / ".codex-tmp/SkillOrchestra"


def split(tasks):
    fit, val = [], []
    for level, n in ((1, 13), (2, 3), (3, 4)):
        ids = sorted((k for k, v in tasks.items() if v["level"] == level),
                     key=lambda k: sha256(("42/"+k).encode()).digest())
        val.extend(ids[:n])
        fit.extend(ids[n:])
    if len(set(fit)) != 80 or len(set(val)) != 20 or set(fit) & set(val):
        raise ValueError("Unexpected development inventory")
    return sorted(fit), sorted(val)


def assess(env, text):
    trial = deepcopy(env)
    result = trial.act(text)
    if result.get("name") == "ToolSearcher":
        return "search", bool(set(trial.visible) - set(env.visible))
    if result.get("name") == "Finish":
        return "answer", bool(trial.answer) and len(trial.done) == len(trial.calls)
    return "act", bool(trial.done - env.done)


def fit():
    sys.path.insert(0, str(UPSTREAM))
    from skillorchestra.core.handbook import SkillHandbook
    from skillorchestra.core.types import Skill
    tasks, banks, fixtures = dev.load()
    train, val = split(tasks)
    book = SkillHandbook()
    names = dict(search="Reveal new schemas", act="Advance API execution",
                 verify="Produce a usable candidate", answer="Finish after tool coverage")
    for m, roles in so.ROLES.items():
        book.add_mode(m, so.MODES[m])
        book.add_skill(Skill(skill_id=m, name=names[m], mode=m, description=so.MODES[m]))
        for role in roles:
            book.get_or_create_agent_profile(m+"__"+role, m, so.EXPERT)
    seen, hashes = set(), {}
    for variant in ("jev", "jev_progress", "jev_progress_mask"):
        folder = SOURCE / variant
        lock = read(folder/"locked.json")
        for uid in train:
            path = folder/(uid+".json")
            if digest(path.read_bytes()) != lock[uid]:
                raise ValueError(f"Unlocked trace {path}")
            hashes[variant+"/"+uid] = lock[uid]
            t = read(path)
            task = tasks[uid]
            if t["episode"] != uid or task["initial"] != t["initial"]:
                raise ValueError("Wrong training input")
            env = dev.Replay(task, banks.get(str(task["level"]), {}), fixtures[uid])
            for step in t["steps"]:
                lo, hi = step["event_range"]
                for e in t["events"][lo:hi]:
                    role = e["kind"]
                    if role not in so.episode.ROLES:
                        continue
                    if e["state"]["task"] != env.view():
                        raise ValueError(f"Replay state drift {uid}")
                    text = e["raw"].strip()
                    key = (uid, so.episode.fingerprint(env.view()), role, text)
                    if key in seen:
                        continue
                    seen.add(key)
                    kind, good = assess(env, text)
                    for mode in (kind, "verify"):
                        if role not in so.ROLES[mode]:
                            continue
                        p = book.get_agent_profile(mode+"__"+role)
                        book.update_competence(p.agent_id, mode, good)
                        p.total_attempts += 1
                        p.total_successes += int(good)
                        p.cost_stats.update(e["input"], e["output"], e["seconds"], e["usd"])
                if env.act(step["prediction"]["call"]) != step["action"]:
                    raise ValueError("Training action drift")
    stats = {}
    for key, p in book.agent_profiles.items():
        stats[key] = dict(n=p.total_attempts, good=p.total_successes, cost=p.cost_stats.avg_cost_usd)
        p.strengths = [so.episode.ROLES[key.split("__")[1]], f"Observed drafts: {p.total_attempts}"]
    if book.validate():
        raise ValueError(book.validate())
    prompt = ("Historical draft scores are development proxies, not task accuracy. "
              "Very small counts are uncertain. Missing scores mean unknown. "
              "Verification measures draft usability, answer measures prior coverage only.\n" + book.as_prompt())
    data = dict(fit=train, validation=val, traces_sha256=so.episode.fingerprint(hashes),
                source_sha256={n:digest((UPSTREAM/"skillorchestra/core"/n).read_bytes())
                               for n in ("handbook.py","types.py")},
                stats=stats, prompt=prompt, prompt_sha256=digest(prompt.encode()))
    if BOOK.exists() and read(BOOK) != data:
        raise ValueError("Handbook changed. Version the handbook before refitting.")
    save(BOOK, data)
    print(len(seen), "unique drafts", len(prompt), "characters", stats)


if __name__ == "__main__":
    fit()
