"""Generate the frozen ToolSandbox router configurations for the 129-task report."""
import argparse
from copy import deepcopy
from pathlib import Path

import yaml

from routerlab.toolsandbox.config import load_config


ROOT = Path(__file__).resolve().parents[1]
CONFIGS = ROOT / "configs/toolsandbox"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("routers", nargs="*", help="Router profiles to generate. Defaults to all profiles.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "runs/toolsandbox/official-configs")
    args = parser.parse_args()
    baseline_path = CONFIGS / "official_single_cap7.yaml"
    baseline = yaml.safe_load(baseline_path.read_text(encoding="utf-8"))
    profiles = yaml.safe_load((CONFIGS / "official_router_profiles.yaml").read_text(encoding="utf-8"))
    selection = args.routers or list(profiles)
    if missing := set(selection) - profiles.keys():
        parser.error(f"Unknown profiles: {', '.join(sorted(missing))}")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    for name in selection:
        profile = profiles[name]
        config = deepcopy(baseline)
        config["run_name"] = profile["run_name"]
        manifest = (baseline_path.parent / config["dataset"]["manifest"]).resolve()
        config["dataset"]["manifest"] = str(manifest)
        config["workflow"].pop("single_agent_dispatch_cap")
        config["workflow"].update(method="e3", router=profile["router"], router_state="evidence_only")
        config["router_model"] = profile["router_model"]
        if "output_cap" in profile:
            config["output_caps"]["router"] = profile["output_cap"]
        config_path = args.output_dir / f"{name}.yaml"
        config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
        load_config(config_path)
        print(config_path)


if __name__ == "__main__":
    main()
