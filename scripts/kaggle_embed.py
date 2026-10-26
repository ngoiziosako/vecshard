# vecshard: embed MS MARCO for the partitioning experiment (Kaggle GPU notebook).
#
# Settings needed: Accelerator = GPU T4, Internet = On.
# Output (in /kaggle/working, download into the project's data/ folder):
#   msmarco_corpus.npy   (N_PASSAGES x 384, float16)
#   msmarco_queries.npy  (N_QUERIES  x 384, float16)
#   msmarco_drift.npy    (N_DRIFT    x 384, float16)  passages from a different topic (TREC-COVID)
#   manifest.json        what was embedded, with which model, and timings
#
# All vectors are L2-normalised, so inner product = cosine similarity.
import json
import os
import subprocess
import sys
import time

N_PASSAGES = int(os.environ.get("N_PASSAGES", 1_000_000))
N_QUERIES = int(os.environ.get("N_QUERIES", 5_000))
DRIFT_SHARE = float(os.environ.get("DRIFT_SHARE", 0.2))
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
OUT = "/kaggle/working" if os.path.isdir("/kaggle/working") else "data"
BATCH = 512

CORPUS_SOURCES = ["mteb/msmarco", "Hyukkyu/beir-msmarco", "BeIR/msmarco"]
DRIFT_SOURCES = ["mteb/trec-covid", "BeIR/trec-covid"]

try:
    import sentence_transformers  # noqa: F401
    import datasets  # noqa: F401
except ImportError:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                           "sentence-transformers", "datasets"])

import numpy as np
import torch
from datasets import load_dataset
from sentence_transformers import SentenceTransformer

device = "cuda" if torch.cuda.is_available() else "cpu"
print("device:", device, torch.cuda.get_device_name(0) if device == "cuda" else "")
model = SentenceTransformer(MODEL, device=device)
if device == "cuda":
    model.half()  # fp16 on the T4: ~2x faster, same embeddings to 3 decimals


def stream(repo: str, config: str):
    last = None
    for split in (config, "train", "test", "dev"):
        try:
            ds = load_dataset(repo, config, split=split, streaming=True)
            next(iter(ds))
            return ds
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"{repo}/{config}: {last}")


def first_working(repos, config):
    for repo in repos:
        try:
            ds = stream(repo, config)
            print(f"using {repo} [{config}]")
            return repo, ds
        except Exception as e:  # noqa: BLE001
            print(f"  {repo} [{config}] not usable: {str(e)[:150]}")
    raise RuntimeError(f"no source worked for {config}: {repos}")


def take_texts(ds, n, with_title=True):
    out = []
    for row in ds:
        title = (row.get("title") or "") if with_title else ""
        text = row.get("text") or ""
        out.append((title + ". " + text) if title else text)
        if len(out) >= n:
            break
    return out


def embed(texts, name):
    t0 = time.time()
    vec = model.encode(texts, batch_size=BATCH, show_progress_bar=True,
                       normalize_embeddings=True, convert_to_numpy=True)
    vec = vec.astype(np.float16)
    path = os.path.join(OUT, f"msmarco_{name}.npy")
    np.save(path, vec)
    secs = time.time() - t0
    print(f"{name}: {vec.shape} in {secs:.0f}s -> {path} ({os.path.getsize(path) / 1e6:.0f} MB)")
    return {"rows": int(vec.shape[0]), "dim": int(vec.shape[1]), "seconds": round(secs, 1)}


manifest = {"model": MODEL, "device": device, "dtype": "float16", "normalized": True}
t_start = time.time()

repo, corpus_ds = first_working(CORPUS_SOURCES, "corpus")
texts = take_texts(corpus_ds, N_PASSAGES)
manifest["corpus_source"] = repo
manifest["corpus"] = embed(texts, "corpus")
n_corpus = len(texts)
del texts

_, query_ds = first_working([repo] + [r for r in CORPUS_SOURCES if r != repo], "queries")
manifest["queries"] = embed(take_texts(query_ds, N_QUERIES, with_title=False), "queries")

drift_repo, drift_ds = first_working(DRIFT_SOURCES, "corpus")
manifest["drift_source"] = drift_repo
manifest["drift"] = embed(take_texts(drift_ds, int(n_corpus * DRIFT_SHARE)), "drift")

manifest["total_minutes"] = round((time.time() - t_start) / 60, 1)
with open(os.path.join(OUT, "manifest.json"), "w") as f:
    json.dump(manifest, f, indent=2)
print(json.dumps(manifest, indent=2))
