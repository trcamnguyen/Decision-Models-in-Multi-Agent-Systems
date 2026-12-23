"""API-Bank Jev-LiteMAS + Progress + Structured Regeneration.

The workflow owns all transitions. The only new generation format is for
the rejected draft's author after REVISE. No scorer is visible to the client.
"""
from . import action_edit as edit, backend, episode, etp30, progress, workflow

ARMS = ("core", "progress", "instruction", "structured")
EXAMPLE = " Output only one single-line API call in square brackets. Put the actual tool name directly before the opening parenthesis. Supply its arguments as named parameters. Example of syntax only for a fictional tool: [FindBook(title='Dune')]. Use a tool and values from the task. Do not add explanations or code fences."


def visible(point, catalog):
    task = point.public(catalog)
    known = {t["name"]: t for t in task["tools"]}
    for event in task["history"]:
        if event.get("name") == "ToolSearcher" and event.get("output"):
            result = event["output"]
            for item in result if isinstance(result, list) else [result]:
                if item["name"] in catalog[point.level]:
                    known[item["name"]] = catalog[point.level][item["name"]]
    task["tools"] = list(known.values())
    assert "target" not in task and "Finish" not in known
    return task


class Policy:
    def __init__(self, client, arm, *, strict, example=False):
        if arm not in ARMS or (example and not strict):
            raise ValueError("Unsupported protocol")
        self.client, self.events = client, client.events
        self.arm, self.strict, self.example = arm, strict, example
        self.reviews = 0

    def decide(self, contract, state):
        # Episode ProgressBackend applies the feature projection itself.
        if not self.strict:
            return self.client.decide(contract, state)
        if self.arm != "core":
            features = progress.features(state, state["remaining_generations"], self.reviews)
            state = dict(state, progress=features)
        return backend.Backend.decide(self.client, contract, state)

    def generate(self, role, prompt, state):
        drafts = state["drafts"]
        if role == "review":
            self.reviews += 1
            if self.strict:
                return backend.Backend.generate(self.client, role, prompt, state)
            return self.client.generate(role, prompt, state)
        repair = drafts and drafts[-1].get("verdict") == "REVISE"
        if repair and self.arm in ("instruction", "structured"):
            if drafts[-1]["author"] != role or not drafts[-1].get("feedback"):
                raise ValueError("Repair requires the original author and feedback")
            rules, roles = ((workflow.RULES, workflow.POOL) if self.strict else
                            (episode.RULES, episode.ROLES))
            prefix = rules + " " + roles[role] + edit.REPAIR
            if self.arm == "structured":
                view = dict(state, action_names=edit.names(state, strict=self.strict))
                fmt = edit.STRUCTURED.split(" To finish,")[0] if self.strict else edit.STRUCTURED
                raw = backend.Backend.generate(self.client, role, prefix + edit.COMMON + fmt, view)
                event = self.events[-1]
                rendered = None
                if event["finish"] == "stop":
                    try:
                        rendered = edit.render(*edit.decode(state, raw, strict=self.strict))
                    except (ValueError, RecursionError):
                        pass
                event["sr_rendered"] = rendered
                # Preserve invalid output for the normal screening path.
                return rendered if rendered is not None else raw
            prompt = prefix + (workflow.FORMAT if self.strict else episode.FORMAT)
        elif not self.strict:
            return self.client.generate(role, prompt, state)
        if self.example:
            prompt = prompt.removesuffix(workflow.FORMAT) + EXAMPLE
        return backend.Backend.generate(self.client, role, prompt, state)


def predict(task, client, arm="structured", *, example=False):
    policy = Policy(client, arm, strict=True, example=example)
    return workflow.predict(task, policy, "jev", etp30.PER_ACTION)


def run_episode(task, level, client, arm="structured"):
    policy = Policy(client, arm, strict=False)
    mode = "jev" if arm == "core" else "jev_progress"
    return progress.run_episode(task, level, policy, mode)
