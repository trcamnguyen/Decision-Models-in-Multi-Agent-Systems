"""Authenticated, scale-to-zero Telecom worker. Deploy with modal deploy."""

import subprocess

import modal


APP_NAME = "routerlab-telecom-qwen35-9b"
MODEL_ID = "Qwen/Qwen3.5-9B"
REVISION = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
MODEL_DIR = "/models/qwen35-9b"
PORT = 8000
app = modal.App(APP_NAME)


def download_weights():
    # Build on CPU once. No workspace files, credentials or GPU needed.
    from huggingface_hub import snapshot_download

    snapshot_download(
        repo_id=MODEL_ID,
        revision=REVISION,
        local_dir=MODEL_DIR,
        allow_patterns=["*.safetensors", "*.json", "*.jinja", "*.txt", "*.tiktoken"],
    )


image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libgomp1", "libgl1", "libglib2.0-0")
    .uv_pip_install("vllm==0.35.0")
    .run_function(download_weights, timeout=1800)
    .env({"HF_HUB_OFFLINE": "1", "VLLM_NO_USAGE_STATS": "1"})
)


@app.function(
    image=image,
    gpu="L40S",
    cpu=2,
    memory=16384,
    min_containers=0,
    buffer_containers=0,
    max_containers=1,
    scaledown_window=300,
    startup_timeout=600,
    timeout=600,
)
@modal.concurrent(max_inputs=8)
@modal.web_server(PORT, startup_timeout=540, requires_proxy_auth=True)
def serve():
    subprocess.Popen([
        "vllm", "serve", MODEL_DIR, "--host", "0.0.0.0", "--port", str(PORT),
        "--served-model-name", "qwen/qwen3.5-9b", MODEL_ID,
        "--dtype", "bfloat16", "--language-model-only", "--max-model-len", "65536",
        "--max-num-seqs", "8", "--enable-prefix-caching", "--enforce-eager",
        "--enable-auto-tool-choice", "--tool-call-parser", "qwen3_coder",
        "--reasoning-parser", "qwen3",
        "--default-chat-template-kwargs", '{"enable_thinking":false}',
        "--generation-config", "vllm",
    ])
