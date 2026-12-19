"""Immutable, checkout-relative source inventory and verified v1 entry points."""
import hashlib
import json
from pathlib import Path
from .core import Mode, MAX_REVISIONS, VERSION, features

ROOT = Path(__file__).resolve().parents[3]
LOCK = "configs/litemas/v1.lock.json"
SPEC = "configs/litemas/v1.json"
DEPENDENCIES = """
__init__ config contracts capabilities decision_models database/__init__ database/clients
apibank/__init__ apibank/backend apibank/data apibank/episode apibank/etp30
apibank/progress apibank/validated apibank/workflow
tau2_global tau2_dynamic tau2_dynamic_v3 tau2_dynamic_v31 tau2_dynamic_v32
tau2_jev_litemas telecom/__init__ telecom/contracts telecom/state
toolsandbox/__init__ toolsandbox/config toolsandbox/continuation toolsandbox/contracts toolsandbox/currency
toolsandbox/current_state toolsandbox/handoff toolsandbox/official toolsandbox/operations
toolsandbox/parsing toolsandbox/policies toolsandbox/prompts toolsandbox/reply_fill
toolsandbox/routing_review toolsandbox/workflow
""".split()


def snapshot(root=ROOT):
    protocol = json.loads((root/SPEC).read_bytes())
    if (protocol["version"] != VERSION or protocol["modes"] != [m.value for m in Mode]
            or protocol["max_revisions"] != MAX_REVISIONS
            or protocol["fields"] != list(features([],0,0,0))):
        raise ValueError("Protocol and runtime disagree")
    paths = {SPEC,"configs/toolsandbox/official_single_cap7.yaml","scripts/verify_litemas_v1.py",
             "scripts/check_litemas_replay.py","docs/LITEMAS_RESEARCH_V1_VI.md",
             "docs/LITEMAS_FRAMEWORK_V1_VI.md","docs/LITEMAS_IMPLEMENTATION_V1_VI.md"}
    paths.update(v["cohort"] for v in protocol["benchmarks"].values())
    paths.update("src/routerlab/"+name+".py" for name in DEPENDENCIES)
    for pattern in ("src/routerlab/litemas/*.py","tests/test_litemas_*.py"):
        paths.update(p.relative_to(root).as_posix() for p in root.glob(pattern))
    # Canonical line endings make the same checkout portable across Windows and Linux.
    hashes = {name:hashlib.sha256((root/name).read_bytes().replace(b"\r\n",b"\n")).hexdigest()
              for name in sorted(paths)}
    return dict(version=VERSION, algorithm="sha256-lf", files=hashes)


def verify(root=ROOT):
    expected = json.loads((root/LOCK).read_bytes())
    actual = snapshot(root)
    if expected != actual:
        left,right = expected["files"],actual["files"]
        diff = [k for k in sorted(set(left)|set(right)) if left.get(k)!=right.get(k)]
        raise ValueError("Frozen LiteMAS source drift: " + ", ".join(diff))
    return actual


def prepare(benchmark, mode):
    """Verify once per process before accepting work. No module-level native dependencies."""
    verify()
    mode = Mode(mode)
    settings = json.loads((ROOT/SPEC).read_bytes())["benchmarks"][benchmark]
    if benchmark == "apibank":
        from . import apibank as api
        actual = dict(actions=api.episode.ACTION_LIMIT, per_action=api.etp30.PER_ACTION,
                      generations=api.etp30.MULTI_LIMIT)
        if actual != settings["budget"]:
            raise ValueError("Incorrect API-Bank limits")
        def run(initial, level, client):
            return api.run_episode(initial, level, client, mode)
    elif benchmark == "toolsandbox":
        from . import toolsandbox as ts
        def run(spec, scenarios, config, clients, **kwargs):
            official = ts.official_config(config["router_model"],kind=config["workflow"]["router"])
            for key in ("workflow","budget","expert_pool","models","user_simulator_model",
                        "output_caps","requests","protocol","retry","dataset"):
                if config[key] != official[key]:
                    raise ValueError("ToolSandbox protocol drift: "+key)
            if config["budget"] != settings["budget"]:
                raise ValueError("Incorrect ToolSandbox limits")
            return ts.run_episode(spec, scenarios, config, clients, mode, **kwargs)
    elif benchmark == "tau2":
        from . import tau2
        def run(obj, bundle, **kwargs):
            if obj.max_steps != settings["budget"]["max_steps"]:
                raise ValueError("Incorrect native step cap")
            return tau2.attach(obj,bundle,mode,**kwargs)
    else:
        raise ValueError(benchmark)
    return run
