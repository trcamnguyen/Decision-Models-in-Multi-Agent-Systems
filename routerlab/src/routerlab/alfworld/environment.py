from __future__ import annotations

from pathlib import Path


class AlfredEpisode:
    """One official AlfredTWEnv gym instance; keep evaluator fields private."""

    def __init__(self, alfred, gamefile: Path):
        self.alfred = alfred
        self.gamefile = gamefile.resolve()
        self.env = None
        self.private_won = False

    def __enter__(self):
        self.alfred.game_files = [str(self.gamefile)]
        self.alfred.num_games = 1
        self.env = self.alfred.init_env(batch_size=1)
        return self

    def __exit__(self, *_):
        if self.env is not None:
            self.env.close()

    @staticmethod
    def _public(observations, infos):
        # Explicit allowlist: never hand full infos to a model or public logger.
        return {"observation": str(observations[0]),
                "admissible_commands": list(infos["admissible_commands"][0])}

    def reset(self):
        observations, infos = self.env.reset()
        actual = Path(infos["extra.gamefile"][0]).resolve()
        if actual != self.gamefile:
            raise RuntimeError(f"Reset game mismatch: {actual.name}")
        self.private_won = bool(infos["won"][0])
        return self._public(observations, infos)

    def step(self, action: str):
        observations, _scores, dones, infos = self.env.step([action])
        self.private_won = bool(infos["won"][0])
        return self._public(observations, infos), bool(dones[0])


def make_alfred(data_root: Path, max_steps: int):
    try:
        from alfworld.agents.environment.alfred_tw_env import AlfredTWEnv
    except ImportError as exc:
        raise RuntimeError("Install alfworld and textworld in a supported Linux environment") from exc
    root = data_root.resolve()
    config = {
        "dataset": {"eval_id_data_path": str(root / "json_2.1.1" / "valid_seen"),
                    "num_eval_games": -1},
        "general": {"training_method": "dagger"},
        "dagger": {"training": {"max_nb_steps_per_episode": max_steps}},
        "env": {"task_types": list(range(1, 7)), "goal_desc_human_anns_prob": 0,
                "expert_type": "handcoded", "domain_randomization": False},
    }
    return AlfredTWEnv(config, train_eval="eval_in_distribution")
