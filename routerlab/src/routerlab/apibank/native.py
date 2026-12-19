"""Run the upstream APIs in a single-process CLI. The upstream uses cwd-relative files."""
import json
import os
import re
import sys
from contextlib import ExitStack, chdir, contextmanager
from copy import deepcopy
from functools import lru_cache
from unittest.mock import patch

from .data import MODEL_HASH, digest


@contextmanager
def native(root):
    repo = root / "upstream/api-bank"
    model = root / "minilm"
    if digest((model / "model.safetensors").read_bytes()) != MODEL_HASH:
        raise ValueError("Wrong ToolSearcher weights")
    with ExitStack() as stack:
        # Restoring the entire process environment drops empty Git config values on Windows.
        for key, value in {"HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_PROGRESS_BARS": "1",
                           "NLTK_DATA": str(root / "nltk_data")}.items():
            if key in os.environ:
                stack.callback(os.environ.__setitem__, key, os.environ[key])
            else:
                stack.callback(os.environ.pop, key, None)
            os.environ[key] = value
        stack.enter_context(chdir(repo))
        sys.path.insert(0, str(repo))
        stack.callback(sys.path.remove, str(repo))
        import nltk
        import torch
        from sentence_transformers import SentenceTransformer
        from tool_manager import ToolManager
        from api_call_extraction import parse_api_call
        from lv3_evaluator import split_by_uppercase
        import apis.tool_search as l12
        import lv3_apis.tool_search as l3

        nltk.data.path.insert(0, str(root / "nltk_data"))
        stack.callback(nltk.data.path.pop, 0)
        nltk.data.find("tokenizers/punkt_tab/english/")
        stack.callback(torch.set_num_threads, torch.get_num_threads())
        torch.set_num_threads(1)

        @lru_cache(maxsize=1)
        def load(name):
            if name != "sentence-transformers/paraphrase-MiniLM-L3-v2":
                raise ValueError("Unexpected ToolSearcher model")
            encoder = SentenceTransformer(str(model), device="cpu", local_files_only=True)
            encoder.encode = lru_cache(maxsize=512)(encoder.encode)
            return encoder

        # Cache only the official embedding function. The ranking and checker are upstream.
        for module in (l12, l3):
            stack.enter_context(patch.object(module, "SentenceTransformer", load))
        load("sentence-transformers/paraphrase-MiniLM-L3-v2")
        dirs = {1: "./apis", 2: "./apis", 3: "./lv3_apis"}
        catalog = {}
        for level, folder in dirs.items():
            manager = ToolManager(folder)
            catalog[level] = {n: json.loads(manager.get_api_description(n)) for n in manager.list_all_apis()}

        def score(point, call):
            if not call or not re.fullmatch(r"\[\w+\(.*\)\]", call) or re.search(r"\)\]\s*,?\s*\[", call):
                return dict(correct=False, reason="invalid_format")
            name, args = parse_api_call(call)
            if name != point.target["api_name"]:
                return dict(correct=False, reason="wrong_name", name=name)
            if name in ("Dictionary", "Translate"):
                raise ValueError("Online API outside protocol")
            if name == "ToolSearcher" and point.level == 3 and "keywords" in args:
                args["keywords"] = split_by_uppercase(args["keywords"])
            tools = ToolManager(dirs[point.level])
            try:
                result = tools.api_call(name, **args)
            except (AssertionError, TypeError, ValueError, KeyError) as exc:
                return dict(correct=False, reason="invalid_arguments", error=str(exc))
            if name in ("SearchEngine", "ToolSearcher") and result.get("exception"):
                if "NoneType" not in result["exception"]:
                    raise RuntimeError(result["exception"])
            try:
                ok = tools.init_tool(name).check_api_call_correctness(result, deepcopy(point.target["result"]))
            except (AssertionError, KeyError):
                ok = False
            return dict(correct=bool(ok), reason="pass" if ok else "checker_rejected", result=result)

        yield catalog, score


def reference(point):
    def render(value):
        if isinstance(value, list) or (isinstance(value, str) and value.startswith("[") and value.endswith("]")):
            return str(value)
        return f"'{value}'"

    args = ", ".join(f"{k}={render(v)}" for k, v in point.target["param_dict"].items())
    return f"[{point.target['api_name']}({args})]"
