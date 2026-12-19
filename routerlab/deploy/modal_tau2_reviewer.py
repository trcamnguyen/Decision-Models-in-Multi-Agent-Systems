"""Isolated, scale-to-zero Qwen reviewer for the V4 experiment."""
import subprocess
import modal

MODEL = "Qwen/Qwen3.5-4B"
REV = "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"
app = modal.App("routerlab-tau2-review-qwen35-4b")


def download(repo, revision):
    from huggingface_hub import snapshot_download
    snapshot_download(repo_id=repo, revision=revision, local_dir="/models/reviewer",
                      allow_patterns=["*.safetensors", "*.json", "*.jinja", "*.txt", "*.tiktoken"])


image = (modal.Image.debian_slim(python_version="3.12")
         .apt_install("libgomp1", "libgl1", "libglib2.0-0")
         .uv_pip_install("vllm==0.35.0")
         .run_function(download, args=(MODEL, REV), timeout=1800)
         .env({"HF_HUB_OFFLINE":"1","VLLM_NO_USAGE_STATS":"1"}))


@app.function(image=image, gpu="L4", cpu=2, memory=16384, min_containers=0,
              buffer_containers=0, max_containers=1, scaledown_window=300, startup_timeout=600, timeout=600)
@modal.concurrent(max_inputs=8)
@modal.web_server(8000, startup_timeout=540, requires_proxy_auth=True)
def serve():
    subprocess.Popen([
        "vllm","serve","/models/reviewer","--host","0.0.0.0","--port","8000",
        "--served-model-name",MODEL,"--dtype","bfloat16","--language-model-only",
        "--max-model-len","32768","--max-num-seqs","8","--enable-prefix-caching",
        "--enforce-eager","--reasoning-parser","qwen3","--generation-config","vllm",
        "--default-chat-template-kwargs",'{"enable_thinking":false}',
    ])
