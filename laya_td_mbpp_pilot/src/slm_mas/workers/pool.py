"""Worker dùng cho thí nghiệm chọn pool (trục MBPP+) và cho orchestrator sau này.

Mọi đường chạy (batch offline trên Modal, orchestrator) phải dựng prompt và trích xuất
code qua các hàm ở đây, để worker được đo chính là worker được gọi về sau.
Không phụ thuộc vLLM/transformers ở mức module: tokenizer được truyền vào.
"""
from pathlib import Path
import re

import yaml

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = ROOT / "configs/pool_workers.yaml"
TASK_PLACEHOLDER = "{task_prompt}"
# Khối ```python có rào đóng. Chỉ nhận đúng nhãn "python" (mục 6 của pool-selection-criteria.md).
_PYTHON_BLOCK = re.compile(r"```python[ \t]*\r?\n(.*?)```", re.S)


def load_pool_config(path=None):
    path = Path(path or DEFAULT_CONFIG).resolve()
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["project_root"] = str(path.parent.parent if path.parent.name == "configs" else path.parent)
    ids = [w["id"] for w in config["workers"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate worker id")
    for worker in config["workers"]:
        if worker["model"] not in config["backbones"]:
            raise ValueError(f"{worker['id']}: backbone {worker['model']} has no pinned revision")
        if worker["prompt_id"] not in config["prompts"]:
            raise ValueError(f"{worker['id']}: unknown prompt {worker['prompt_id']}")
    if config["generation"]["temperature"] != 0 or config["generation"]["quantization"] is not None:
        raise ValueError("pool selection requires greedy decoding without quantization")
    return config


def worker_spec(config, worker_id):
    """Trả về spec đầy đủ của một worker: model, revision, size_b, prompt_id, max_new_tokens."""
    worker = next(w for w in config["workers"] if w["id"] == worker_id)
    backbone = config["backbones"][worker["model"]]
    prompt = config["prompts"][worker["prompt_id"]]
    return {"id": worker_id, "model": worker["model"], "revision": backbone["revision"],
            "size_b": backbone["size_b"], "prompt_id": worker["prompt_id"],
            "max_new_tokens": prompt["max_new_tokens"]}


def load_template(config, prompt_id):
    text = (Path(config["project_root"]) / config["prompts"][prompt_id]["file"]).read_text(encoding="utf-8")
    if text.count(TASK_PLACEHOLDER) != 1:
        raise ValueError(f"{prompt_id}: template must contain {TASK_PLACEHOLDER} exactly once")
    return text


def build_messages(config, prompt_id, task_prompt, template=None):
    """Messages chat cho một bài; `task_prompt` là trường `prompt` của EvalPlus MBPP+ v0.2.0, giữ nguyên."""
    template = template if template is not None else load_template(config, prompt_id)
    return [{"role": "system", "content": config["system_prompt"]},
            {"role": "user", "content": template.replace(TASK_PLACEHOLDER, task_prompt)}]


def chat_token_ids(tokenizer, messages):
    """Token id theo chat template của chính model (không tokenize lại chuỗi, tránh BOS kép)."""
    ids = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, return_dict=False)
    return list(ids)


def extract_last_python_block(text):
    """Code trong khối ```python cuối cùng; None nếu không có (=> extraction_failed, tính là fail)."""
    matches = _PYTHON_BLOCK.findall(text or "")
    if not matches:
        return None
    return matches[-1].strip("\n") + "\n"
