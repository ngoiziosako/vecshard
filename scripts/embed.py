"""Embed a real text-retrieval dataset once and save it as .npy files.

    python scripts/embed.py --max-passages 1000000            # MS MARCO from BEIR
    python scripts/embed.py --max-passages 100000 --device cpu

Writes data/msmarco_corpus.npy, data/msmarco_queries.npy and data/msmarco_drift.npy
(the drift set comes from a different BEIR corpus, TREC-COVID, so its topics
are new to the cluster router).

Embedding 1M passages takes hours on a laptop CPU. Running this script on a
free Kaggle GPU notebook and downloading the three .npy files is much faster.
Requires:  pip install sentence-transformers[onnx] datasets
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def encode(model, texts: list[str], batch: int) -> np.ndarray:
    return model.encode(texts, batch_size=batch, show_progress_bar=True,
                        normalize_embeddings=True, convert_to_numpy=True).astype(np.float32)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="msmarco")
    ap.add_argument("--corpus", default="Hyukkyu/beir-msmarco",
                    help="Hugging Face dataset id in BEIR format (Parquet; works with datasets 4.x)")
    ap.add_argument("--drift-corpus", default="BeIR/trec-covid")
    ap.add_argument("--model", default="sentence-transformers/all-MiniLM-L6-v2")
    ap.add_argument("--max-passages", type=int, default=1_000_000)
    ap.add_argument("--max-queries", type=int, default=5_000)
    ap.add_argument("--drift-share", type=float, default=0.2)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--device", default=None, help="cpu / cuda; default picks automatically")
    ap.add_argument("--onnx", action="store_true", help="use the ONNX backend (faster on CPU)")
    a = ap.parse_args()

    from datasets import load_dataset
    from sentence_transformers import SentenceTransformer

    kwargs = {"backend": "onnx"} if a.onnx else {}
    model = SentenceTransformer(a.model, device=a.device, **kwargs)
    DATA.mkdir(exist_ok=True)

    def stream(dataset_id: str, config: str):
        # BEIR mirrors name the split differently ("corpus", "queries" or "train").
        last = None
        for split in (config, "train", "test"):
            try:
                return load_dataset(dataset_id, config, split=split, streaming=True)
            except Exception as e:  # noqa: BLE001
                last = e
        raise RuntimeError(f"could not load {dataset_id}/{config}: {last}")

    def passages(dataset_id: str, n: int) -> list[str]:
        ds = stream(dataset_id, "corpus")
        out = []
        for row in ds:
            title = row.get("title") or ""
            out.append((title + ". " if title else "") + row["text"])
            if len(out) >= n:
                break
        return out

    print(f"loading up to {a.max_passages:,} passages from {a.corpus} ...")
    texts = passages(a.corpus, a.max_passages)
    np.save(DATA / f"{a.name}_corpus.npy", encode(model, texts, a.batch))

    print("loading queries ...")
    qds = stream(a.corpus, "queries")
    queries = [r["text"] for _, r in zip(range(a.max_queries), qds)]
    np.save(DATA / f"{a.name}_queries.npy", encode(model, queries, a.batch))

    n_drift = int(len(texts) * a.drift_share)
    print(f"loading {n_drift:,} drift passages from {a.drift_corpus} ...")
    np.save(DATA / f"{a.name}_drift.npy", encode(model, passages(a.drift_corpus, n_drift), a.batch))
    print("done:", *sorted(p.name for p in DATA.glob(f"{a.name}_*.npy")))


if __name__ == "__main__":
    main()
