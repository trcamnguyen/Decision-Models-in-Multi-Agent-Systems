"""S6 / A6: Qwen2.5-7B-Instruct behind vLLM's OpenAI-compatible server on Modal L4.

* Checkpoint pinned to ``a09a35458c702b33eeacc393d103063234e8bc28`` from the shared HF volume.
* vLLM 0.21.0; API key from the Modal secret ``kltn-toolsandbox-endpoint-key``
  (locally the same value goes in ``QWEN25_API_KEY``; the URL + ``/v1`` in ``QWEN25_BASE_URL``).
* ``--max-model-len 32768`` (>= 16,384 required by preflight), served under the HF id so the
  router config's ``checkpoint`` matches. ``--generation-config vllm`` keeps the repo's
  generation_config.json (repetition_penalty, top_p, ...) from silently changing sampling;
  requests set temperature 0. Structured output (``response_format`` json_schema) is vLLM's
  built-in guided decoding.
* One container at most, scales to zero after the window.

  modal deploy deploy/toolsandbox_supplement/modal_qwen25.py
  python deploy/toolsandbox_supplement/endpoint_tool.py check-qwen25 --url <URL>/v1
  modal app stop kltn-toolsandbox-qwen25
"""

from __future__ import annotations

import subprocess

import modal

QWEN = {"repo": "Qwen/Qwen2.5-7B-Instruct", "revision": "a09a35458c702b33eeacc393d103063234e8bc28"}
GPU = "L4"
USD_PER_S = 0.000206                     # modal.com/pricing, looked up 2026-12-16
PORT = 8000

app = modal.App("kltn-toolsandbox-qwen25")
hf_volume = modal.Volume.from_name("kltn-pool-selection-hf")
HF_MOUNT, HF_HOME = "/vol", "/vol/hf"
# vLLM's default torch.compile path needs nvcc; debian_slim has none ("Could not find nvcc"), so the
# engine failed to start. A CUDA devel base matching vLLM 0.21's torch (2.11.0+cu130) provides it,
# keeping vLLM's default settings instead of switching to --enforce-eager.
image = (modal.Image.from_registry("nvidia/cuda:13.0.1-devel-ubuntu24.04", add_python="3.12")
         .entrypoint([])
         .uv_pip_install("vllm==0.21.0", "huggingface-hub[hf_transfer]")
         .env({"HF_HOME": HF_HOME, "HF_HUB_OFFLINE": "1"}))


@app.function(image=image, gpu=GPU, volumes={HF_MOUNT: hf_volume},
              secrets=[modal.Secret.from_name("kltn-toolsandbox-endpoint-key")],
              max_containers=1, scaledown_window=600, timeout=3600)
@modal.concurrent(max_inputs=16)
@modal.web_server(port=PORT, startup_timeout=1200, label="kltn-ts-qwen25")
def serve() -> None:
    import os
    from huggingface_hub import snapshot_download
    path = snapshot_download(QWEN["repo"], revision=QWEN["revision"], local_files_only=True)
    subprocess.Popen([
        "vllm", "serve", path,
        "--served-model-name", QWEN["repo"],
        "--host", "0.0.0.0", "--port", str(PORT),
        "--api-key", os.environ["ENDPOINT_API_KEY"],
        "--max-model-len", "32768",
        "--generation-config", "vllm",
        "--seed", "0",
    ])
