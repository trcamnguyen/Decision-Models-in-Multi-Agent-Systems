"""Serve the pilot's pinned Qwen checkpoint on an authenticated Modal endpoint."""

import subprocess

import modal

MODEL = "Qwen/Qwen2.5-Coder-7B-Instruct"
REVISION = "c03e6d358207e414f1eca0bb1891e29f1db0e242"
MODEL_DIR = f"/models/qwen-{REVISION}"

app = modal.App("slm-qwen-pilot")
weights = modal.Volume.from_name("slm-qwen-c03e6d3", create_if_missing=True)

download_image = modal.Image.debian_slim(python_version="3.12").uv_pip_install(
    "huggingface-hub"
)
serve_image = (
    modal.Image.from_registry(
        "nvidia/cuda:12.9.0-devel-ubuntu22.04", add_python="3.12"
    )
    .entrypoint([])
    .uv_pip_install("vllm==0.21.0", "transformers==5.8.1")
)


@app.function(image=download_image, volumes={"/models": weights}, timeout=1800)
def download_weights():
    from huggingface_hub import snapshot_download

    snapshot_download(
        repo_id=MODEL,
        revision=REVISION,
        local_dir=MODEL_DIR,
        allow_patterns=["*.json", "*.safetensors", "*.txt", "*.jinja"],
    )
    weights.commit()


@app.function(
    image=serve_image,
    gpu="L4",
    volumes={"/models": weights},
    min_containers=0,
    max_containers=3,  # v7 dev runs use up to 3 parallel shards; still 1 request per GPU
    scaledown_window=180,
)
@modal.web_server(8000, startup_timeout=300, requires_proxy_auth=True)
def serve():
    subprocess.Popen([
        "vllm", "serve", MODEL_DIR,
        "--served-model-name", MODEL,
        "--host", "0.0.0.0",
        "--port", "8000",
        "--dtype", "bfloat16",
        "--max-model-len", "8192",
        "--max-num-seqs", "1",
        "--generation-config", "vllm",
        "--enforce-eager",
    ])
