"""Set TELECOM_SLM to one of the three keys and deploy this file with Modal."""
import os
import subprocess

import modal


MODELS = {
    "qwen35-2b": ("Qwen/Qwen3.5-2B", "15852e8c16360a2fea060d615a32b45270f8a8fc", "qwen3_coder"),
    "gemma4-e4b": ("google/gemma-4-E4B-it", "4ecc2ba63bcac23ba4a767fc87025b1450f84c9c", "gemma4"),
    "ministral3-8b": ("mistralai/Ministral-3-8B-Instruct-2512", "d2ff65a33fc5f72d77a65a2bc366feefd44ca320", "mistral"),
}
KEY = os.environ.get("TELECOM_SLM", "qwen35-2b")
MODEL_ID, REVISION, PARSER = MODELS[KEY]
APP_NAME = "routerlab-telecom-" + KEY
PORT = 8000
GPU = "L4" if KEY == "qwen35-2b" else "L40S"
# Admit concurrent requests to the same vLLM engine, never a second replica.
MAX_SEQUENCES = 8
app = modal.App(APP_NAME)


def download_weights(key, repo, revision):
    from huggingface_hub import snapshot_download
    patterns = ["*.safetensors", "*.json", "*.jinja", "*.txt", "*.tiktoken"]
    if key == "ministral3-8b":
        patterns = ["consolidated.safetensors", "params.json", "tekken.json",
                    "SYSTEM_PROMPT.txt", "chat_template.jinja"]
    snapshot_download(repo_id=repo, revision=revision, local_dir="/models/" + key,
                      allow_patterns=patterns)


image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libgomp1", "libgl1", "libglib2.0-0")
    .uv_pip_install("vllm==0.35.0")
    .env({"TELECOM_SLM": KEY})
    .run_function(download_weights, args=(KEY, MODEL_ID, REVISION), timeout=1800)
    .env({"HF_HUB_OFFLINE": "1", "VLLM_NO_USAGE_STATS": "1"})
)


@app.function(image=image, gpu=GPU, cpu=2, memory=16384,
              min_containers=0, buffer_containers=0, max_containers=1,
              scaledown_window=300, startup_timeout=600, timeout=600)
@modal.concurrent(max_inputs=MAX_SEQUENCES)
@modal.web_server(PORT, startup_timeout=540, requires_proxy_auth=True)
def serve():
    if KEY == "qwen35-2b":
        subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], check=True)
    flags = []
    if KEY == "ministral3-8b":
        flags = ["--tokenizer-mode", "mistral", "--config-format", "mistral", "--load-format", "mistral"]
    else:
        flags = ["--default-chat-template-kwargs", '{"enable_thinking":false}']
        if KEY == "qwen35-2b":
            flags += ["--reasoning-parser", "qwen3"]
    subprocess.Popen([
        "vllm", "serve", "/models/" + KEY, "--host", "0.0.0.0", "--port", str(PORT),
        "--served-model-name", MODEL_ID, "--dtype", "bfloat16", "--language-model-only",
        "--max-model-len", "65536", "--max-num-seqs", str(MAX_SEQUENCES), "--enable-prefix-caching",
        "--enforce-eager", "--enable-auto-tool-choice", "--tool-call-parser", PARSER,
        "--generation-config", "vllm", *flags,
    ])
