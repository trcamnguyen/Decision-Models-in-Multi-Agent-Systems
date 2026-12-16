"""S4 / A3: PPLX decider v1.1 27B as a System One HTTP endpoint on Modal A100-80GB.

Scoring uses the checkpoint's own inference code (``autojev.model.DecisionModel`` and
``answer``, shipped in the pinned HF repo), exactly as ``pplx_route`` in
``orchestrator_eval/modal_decision.py`` did for MBPP+. Only the transport differs: one HTTP
request per decision in the System One wire format that ``SystemOneHTTPAdapter`` sends:

  POST /v1/systemone  {"model", "state", "questions": {name: {"type": "choice", ...}}}
  ->  {"model", "answers": {name: {"type", "choice", "probabilities", "confidence"}},
       "usage": {"input_tokens", "output_tokens": 0, "cost_usd": 0, "gpu_seconds"}}

* Bearer auth: ``Authorization: Bearer $ENDPOINT_API_KEY`` (Modal secret
  ``kltn-toolsandbox-endpoint-key``; locally the same value goes in ``JEV_API_KEY``).
* ``model`` must equal the pinned name; anything else is rejected (422).
* Inputs over the repo's 8,192-token limit are rejected with HTTP 422 and the repo's own
  message ("no input was truncated"); nothing is cut.
* One container at most (``max_containers=1``), one request at a time; extra requests queue.

  modal deploy deploy/toolsandbox_supplement/modal_pplx.py
  python deploy/toolsandbox_supplement/endpoint_tool.py warm-pplx --url <URL>
  modal app stop kltn-toolsandbox-pplx11
"""

from __future__ import annotations

import sys
import time

import modal

PPLX = {"repo": "perplexity-ai/pplx-decider-v1.1-27b", "revision": "61eca6f0005b60e4b5f673c51fa2fd0035071314"}
MODEL_NAME = f"{PPLX['repo']}@{PPLX['revision']}"
GPU = "A100-80GB"
USD_PER_S = 0.000747                     # modal.com/pricing, looked up 2026-12-16

app = modal.App("kltn-toolsandbox-pplx11")
hf_volume = modal.Volume.from_name("kltn-pool-selection-hf")
HF_MOUNT, HF_HOME = "/vol", "/vol/hf"
# PPLX requirements.txt pins (as in orchestrator_eval), plus the web layer from the same file.
image = (modal.Image.debian_slim(python_version="3.12")
         .uv_pip_install("torch==2.14.0", "torchvision==0.29.0", "transformers==5.17.0", "accelerate==1.15.0",
                         "pillow==12.3.0", "kernels==0.16.1", "flash-linear-attention==0.5.2",
                         "safetensors==0.8.0", "numpy==2.5.3", "huggingface-hub==1.31.0",
                         "fastapi==0.141.1", "uvicorn==0.52.4")
         .env({"HF_HOME": HF_HOME, "HF_HUB_OFFLINE": "1"}))


@app.cls(image=image, gpu=GPU, volumes={HF_MOUNT: hf_volume},
         secrets=[modal.Secret.from_name("kltn-toolsandbox-endpoint-key")],
         max_containers=1, scaledown_window=600, timeout=600, startup_timeout=1800)
class PPLXDecider:
    @modal.enter()
    def load(self) -> None:
        import torch
        from pathlib import Path
        from huggingface_hub import snapshot_download
        self.container_started = time.time()
        path = Path(snapshot_download(PPLX["repo"], revision=PPLX["revision"], local_files_only=True))
        sys.path.insert(0, str(path / "source" / "src"))
        from autojev.model import DecisionModel, answer
        t = time.time()
        self.model = DecisionModel(path, device="cuda")
        self.answer = answer
        self.load_s = time.time() - t
        self.gpu_name = torch.cuda.get_device_name(0)
        self.requests, self.busy_s = 0, 0.0

    @modal.asgi_app(label="kltn-ts-pplx11")
    def web(self):
        import hmac
        import os
        import torch
        from fastapi import FastAPI, Header, HTTPException

        api = FastAPI()
        key = os.environ["ENDPOINT_API_KEY"]

        def auth(authorization: str | None) -> None:
            if not hmac.compare_digest((authorization or "").encode(), f"Bearer {key}".encode()):
                raise HTTPException(401, "Missing or invalid API key.")

        @api.get("/health")
        def health(authorization: str | None = Header(default=None)) -> dict:
            auth(authorization)
            now = time.time()
            return {"model": MODEL_NAME, "gpu": self.gpu_name, "load_s": self.load_s,
                    "container_uptime_s": now - self.container_started, "requests": self.requests,
                    "busy_s": self.busy_s, "temperature": self.model.temperature,
                    "usd_per_s": USD_PER_S}

        @api.post("/v1/systemone")
        def system_one(body: dict, authorization: str | None = Header(default=None)) -> dict:
            auth(authorization)
            if body.get("model") != MODEL_NAME:
                raise HTTPException(422, f"Unknown model {body.get('model')!r}; this endpoint serves {MODEL_NAME}")
            questions = body.get("questions")
            if not isinstance(questions, dict) or not questions or "state" not in body:
                raise HTTPException(422, "Expected state and a non-empty questions mapping")
            started = time.perf_counter()
            answers, input_tokens = {}, 0
            try:
                with torch.inference_mode():
                    for name, question in questions.items():
                        if question.get("type") != "choice":
                            raise ValueError("Only choice questions are used in this study")
                        row = {"state": body["state"],
                               "question": {k: question[k] for k in ("type", "instructions", "criteria") if k in question}}
                        batch = self.model.prepare([row])          # raises over 8,192 tokens, never truncates
                        values = (self.model(batch) / self.model.temperature).softmax(-1).cpu().tolist()[0]
                        answers[name] = self.answer(row["question"], values[:batch.counts[0]])
                        input_tokens += batch.input_tokens
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            elapsed = time.perf_counter() - started
            self.requests += 1
            self.busy_s += elapsed
            return {"model": MODEL_NAME, "answers": answers,
                    "usage": {"input_tokens": input_tokens, "output_tokens": 0, "cost_usd": 0.0,
                              "gpu_seconds": elapsed},
                    "server": {"latency_s": elapsed, "gpu": self.gpu_name}}

        return api
