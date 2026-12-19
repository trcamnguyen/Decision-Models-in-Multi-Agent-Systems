"""Fetch pinned public API-Bank resources. No credentials or inference required."""
import subprocess
from pathlib import Path
from urllib.request import urlopen

from routerlab.apibank.data import REV, HF, MINILM, MODEL_HASH, L3_HASH, build, digest, read


def fetch(url, path, expected=None):
    if not path.exists():
        with urlopen(url, timeout=120) as response:
            data = response.read()
        if expected and digest(data) != expected:
            raise ValueError(f"Unexpected download: {path}")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    if expected and digest(path.read_bytes()) != expected:
        raise ValueError(f"Unexpected file: {path}")


def main():
    root = Path("runs/apibank").resolve()
    root.mkdir(exist_ok=True, parents=True)
    repo = root / "upstream"
    if not repo.exists():
        subprocess.run(["git", "init", str(repo)], check=True)
        git = ["git", "-C", str(repo)]
        # The extension hashes cover CRLF bytes in the upstream checkout.
        subprocess.run(git + ["config", "core.autocrlf", "true"], check=True)
        subprocess.run(git + ["remote", "add", "origin", "https://github.com/AlibabaResearch/DAMO-ConvAI.git"],
                       check=True)
        subprocess.run(git + ["config", "remote.origin.promisor", "true"], check=True)
        subprocess.run(git + ["config", "remote.origin.partialclonefilter", "blob:none"], check=True)
        subprocess.run(git + ["fetch", "--depth=1", "--filter=blob:none", "origin", REV], check=True)
        subprocess.run(git + ["sparse-checkout", "set", "api-bank"], check=True)
        subprocess.run(git + ["checkout", "--detach", REV], check=True)
    fetch(f"https://huggingface.co/datasets/liminghao1630/API-Bank/resolve/{HF}/test-data/level-3.json",
          root / "level-3.json", L3_HASH)
    for name in ("1_Pooling/config.json", "config_sentence_transformers.json", "config.json", "modules.json",
                 "sentence_bert_config.json", "special_tokens_map.json", "tokenizer_config.json",
                 "tokenizer.json", "vocab.txt", "model.safetensors"):
        fetch(f"https://huggingface.co/sentence-transformers/paraphrase-MiniLM-L3-v2/resolve/{MINILM}/{name}",
              root / "minilm" / name, MODEL_HASH if name == "model.safetensors" else None)
    if not (root / "nltk_data/tokenizers/punkt_tab/english").is_dir():
        import nltk
        nltk.download("punkt_tab", download_dir=str(root / "nltk_data"), raise_on_error=True)
    manifest, batch = build(root)
    if read(Path("manifests/apibank_jev_s42.json")) != manifest:
        raise ValueError("Data differs from frozen manifest")
    print(f"Verified {len(batch)} prediction points")


if __name__ == "__main__":
    main()
