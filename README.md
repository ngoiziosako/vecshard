# vecshard — hash vs clustering sharding for a distributed HNSW index

Prototype for the project *Partition Strategy Trade-offs in Distributed Vector
Indexes*. It stores vectors across N storage nodes ("shards"), each holding a
local HNSW index, and compares two ways of splitting the data:

## Guides

- [Beginner setup and reproduction guide](docs/BEGINNER_STEP_BY_STEP_GUIDE.md)

| | Hash sharding | Clustering sharding |
|---|---|---|
| Where a vector goes | `hash(id) mod N` | shard owning its nearest k-means cluster |
| Shards asked per query | all N | only the nearest **p** (you choose p) |
| Strength | balanced, never stale, asks every shard so it never misses a shard holding a neighbour | less fan-out and less traffic; more throughput at lower recall (at equal recall the gap is small: 1.24x hash at 8 shards on the laptop, within about 10% or inconclusive at 2 and 4; see Experiments 10 and 11) |
| Weakness | every query pays for the slowest of N shards | misses neighbours across cluster borders; hot spots; drift |

Only the router differs between the two. Shards, network calls and the HNSW index
are the same code, so at the same settings any difference you measure comes from
partitioning alone. (Experiment 8 also varies hash's HNSW search effort, efSearch,
to compare both strategies at equal recall.)

## How it fits together

```
benchmark client ──query──▶ Coordinator (router + top-k merge) ◀──centroids── k-means trainer
                                 │  hash: all N shards · cluster: top p
            ┌──────────┬─────────┴─┬──────────┐
         shard 0    shard 1     shard 2    shard N-1     (one OS process each, gRPC)
         HNSW index + optional PostgreSQL/pgvector store
```

## Project layout

```
vecshard/            the system itself (a small Python package)
scripts/             running experiments and turning results into tables, plots and reports
tests/               unit and end-to-end tests (python -m unittest discover -s tests)
config.yaml          every experiment setting in one place
data/                embeddings (.npy) and cached exact answers (ground truth); not in git
results/             what the experiments write: reports, CSVs and plots are in git; raw per-query files and logs are not
docker/              Experiment 6: shards in containers
```

**`vecshard/` - the system**

| File | What it does |
|---|---|
| `vecshard/routers.py` | `HashRouter` and `ClusterRouter` (over-partitioned k-means, packed evenly onto shards; optional boundary replication) - the only part that differs between strategies |
| `vecshard/coordinator.py` | routes, fans out in parallel, merges top-k, measures time, nodes, messages, bytes; also adaptive probing |
| `vecshard/shard.py` | one storage node: gRPC server, HNSW index, optional PostgreSQL |
| `vecshard/clients.py` | how the coordinator talks to a shard: over gRPC, or in-process for tests (same interface, both count bytes) |
| `vecshard/cluster.py` | starts N shard processes on your machine (or connects to Docker / remote shards) |
| `vecshard/index.py` | local index: FAISS HNSW (default), hnswlib, or exact (tests) |
| `vecshard/storage.py` | PostgreSQL + pgvector, bulk `COPY`, kept off the query path |
| `vecshard/rpc.py` | loads the gRPC code generated from `vecshard/proto/shard.proto` (generated on first use) |
| `vecshard/data.py` | synthetic topic data, real `.npy` loader, uniform and skewed query workloads |
| `vecshard/metrics.py` | recall@10, latency percentiles, coefficient of variation |

**`scripts/` - experiments and reports**

| File | What it does |
|---|---|
| `scripts/run_benchmark.py` | the full experiment grid → CSVs (command-line flags override `config.yaml`) |
| `scripts/plot_results.py` | CSVs of one run → figures |
| `scripts/summarize.py` | CSVs of one run → a one-page `SUMMARY.md` |
| `scripts/tradeoff_analysis.py` | fair comparison at equal recall (analysis version 3): each strategy's best recall-vs-speed curve read at exactly a target recall, 95% intervals, round-by-round tests (Experiments 8 and 9); plus sensitivity checks (convex-hull curve, settings chosen on one run and measured on another, interval of the ratio) written to `sensitivity.csv` |
| `scripts/report_experiments.py` | all experiment folders → plots, one `RESULTS.md` each, and `results/EXPERIMENTS.md` |
| `scripts/exp*.ps1`, `scripts/run_all_experiments.ps1` | the exact commands behind each experiment (see [Reproducing the experiments](#reproducing-the-experiments)) |
| `scripts/fanout_microbench.py` | the cost of a shard call that does no search work: empty shards, fan-out 1..N (explains the per-call limit on laptop throughput) |
| `scripts/calibrate_adaptive.py` | picks the adaptive-probing margins on held-out queries (before Experiment 4) |
| `scripts/phase1_baseline.py` | one machine, one index, no sharding: the baseline every sharded run is compared with |
| `scripts/embed.py`, `scripts/kaggle_embed.py` / `.ipynb` | real text → embeddings (`.npy`), locally or on a free Kaggle GPU |
| `scripts/pg.py` | install / start / stop the project's own PostgreSQL + pgvector |

**`tests/`**

| File | What it checks |
|---|---|
| `tests/test_vecshard.py` | end-to-end correctness: exact neighbours, recall rises with p, balance, gRPC = in-process |
| `tests/test_routers.py` | where each vector goes: hash values, cluster placement, replication, save/load |
| `tests/test_coordinator.py` | top-k merge, query statistics, adaptive probing rounds, insert placement |
| `tests/test_metrics.py` | the metric definitions (recall, ground truth, latency percentiles, CV) |
| `tests/test_benchmark_cli.py` | `run_benchmark.py` end to end: CSV columns, run names, pinned numbers |
| `tests/test_rounds.py` | `--rep-offset` / `--router-seed` rounds, and refusing to overwrite existing runs |
| `tests/test_analysis.py` | `tradeoff_analysis.py`: intervals, smoothing, interpolation, round-by-round tests, report wording, the Experiment 8 numbers (`tests/golden/`) |
| `tests/test_review_fixes.py` | the fixes after the 23 Oct review: inserts not locked out by searches, efSearch per call (FAISS, also over gRPC), per-shard reply time, leftover-shard detection, empty clusters, new benchmark flags |
| `tests/test_harness.py` | throughput runs, drift and re-clustering (CSV columns and the facts they must show), `report_experiments.py`, the Experiment 9 numbers (`tests/golden/`) |
| `tests/test_postgres.py` | against a real PostgreSQL (skipped if none is running) |

## Quick start (Windows)

```powershell
cd "path\to\vecshard"
powershell -ExecutionPolicy Bypass -File .\setup.ps1     # venv + packages + tests
.\.venv\Scripts\python.exe scripts\run_benchmark.py --quick --no-pg --out quick_check
.\.venv\Scripts\python.exe scripts\plot_results.py --out quick_check
```

`--quick` runs a small grid (20,000 synthetic vectors, N = 2 and 4) in a few
minutes. `--no-pg` skips PostgreSQL storage, so this works before PostgreSQL is
set up; to include it, run `python scripts\pg.py install`, `init` and `start`
first and drop `--no-pg`. Results land in `results/quick_check/`; figures in
`results/quick_check/plots/`. The benchmark refuses to write over runs that already
exist, so use a new `--out` name (or delete the folder) to run it again.

The project was developed and tested with **Python 3.14**. `requirements.txt` names
the packages; `requirements.lock.txt` lists the exact versions that produced the
reported results (`pip install -r requirements.lock.txt` to match them: the k-means
layouts, and so the numbers pinned in the tests, depend on the scikit-learn version).

Versions behind the reported results: Python 3.14 and, for storage, PostgreSQL 16 with
pgvector 0.8.6 (installed by `scripts\pg.py install`). The Docker setup of Experiment 6
(`docker/`) uses Python 3.12 and PostgreSQL 18 (the `pgvector/pgvector:pg18` image) instead.

macOS / Linux: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`,
then the same commands with `.venv/bin/python`.

## The full experiment

1. **Get real embeddings** (once). The fastest way is a free Kaggle GPU:
   create a notebook, set *Accelerator = GPU T4* and *Internet = On* (needs a
   phone-verified Kaggle account), and run `scripts/kaggle_embed.ipynb` (or paste
   `scripts/kaggle_embed.py` into a cell). It embeds 1M MS MARCO passages, 5,000
   queries and a TREC-COVID "drift" set in about 15 to 25 minutes and writes
   float16 `.npy` files; download them from the Output panel into `data/`.

   Or run locally (slow on a laptop CPU):

   ```powershell
   .\.venv\Scripts\pip install -r requirements-embed.txt
   .\.venv\Scripts\python.exe scripts\embed.py --max-passages 1000000 --onnx
   ```


2. **Set** `dataset: msmarco` in `config.yaml` (or pass `--dataset msmarco`).

3. **Run** `scripts\run_benchmark.py`, then `scripts\plot_results.py`.

With 4 cores, `nodes: [2, 4]` gives clean numbers. 8 shards run on a 4-core
laptop too (Experiments 3 and 8 did), but two shards then share each core, so
treat 8-shard latency as pessimistic; a bigger machine avoids that.

## What gets measured

| Output | Contents |
|---|---|
| `results/runs/<run name>.csv` | one row per query: recall, latency by stage, nodes, messages, bytes, index time summed over the shards asked (`sum_index_ms`). Run name: `{strategy}[rep{X}]_p{p}[_ef{ef}]_n{N}_size{S}_{workload}[_d{delay}j{jitter}]_rep{r}` (adaptive: `adaptive_m{margin}` in place of `{strategy}_p{p}`), e.g. `cluster_p1_n4_size100000_uniform_rep0` |
| `results/summary.csv` | one row per run: p50/p95/p99 latency, recall@10, fan-out, bytes/query, busiest-shard share |
| `results/throughput.csv` | queries per second at 1, 4, 16 concurrent clients |
| `results/build.csv` | load time, per-vector insert cost, shard sizes and balance (CV) |
| `results/drift.csv` | after inserting new-topic data: balance, recall on new topics, insert latency |
| `results/recluster.csv` | with `--recluster`: cost (k-means time, vectors moved) and benefit (balance, recall) of re-clustering |
| `results/config_used*.yaml` | the exact settings of the run, after command-line overrides |
| `results/results_table.csv` | the compact table of results (written by `scripts/plot_results.py`) |

With `--out NAME` everything goes to `results/NAME/` instead.

Cross-node traffic is counted (nodes contacted, messages, bytes), not inferred
from clock time, because shards on one laptop talk over loopback. To make the
network visible in latency too, set `network.delay_ms` (e.g. 0.5) in
`config.yaml`: every shard call then pays a fixed delay, like a real hop.

## PostgreSQL (real databases)

Every shard can use its own PostgreSQL database (`vecshard_0`, `vecshard_1`, …),
created automatically. Two ways to use it, set by `index.backend` in `config.yaml`:

| backend | Who answers queries | What PostgreSQL does |
|---|---|---|
| `faiss` (default) | in-memory HNSW in each shard process | durable source of truth: every insert is written with binary `COPY`; a restarted shard rebuilds its index from it (`--recover`) |
| `pgvector` | **PostgreSQL itself**: `ORDER BY embedding <#> query LIMIT k` on a pgvector HNSW index | stores the vectors *and* is the index; inserts after the initial build update the HNSW index live |

### Start the project's own PostgreSQL (no admin, no password)

```powershell
.\.venv\Scripts\python.exe scripts\pg.py install   # once: PostgreSQL 16 + pgvector 0.8.6 from conda-forge
.\.venv\Scripts\python.exe scripts\pg.py start     # localhost:5440, data in .pg\data
.\.venv\Scripts\python.exe scripts\pg.py status    # version, pgvector, shard databases
.\.venv\Scripts\python.exe scripts\pg.py stop
```

`install` needs `.tools\micromamba.exe` (download it once from
https://github.com/mamba-org/micromamba-releases/releases). The cluster lives
entirely inside the project folder and listens only on localhost; it does not
touch any other PostgreSQL on the machine. `config.yaml` already points at it:
`postgresql://postgres@localhost:5440/vecshard_{shard}`. Set `dsn: ""` to run
without PostgreSQL.

Already have PostgreSQL with pgvector? Put its DSN (keep `{shard}`) in
`config.yaml` instead.

### Run the experiment on PostgreSQL

```powershell
# in-memory HNSW for queries, PostgreSQL for durability
.\.venv\Scripts\python.exe scripts\run_benchmark.py --dataset msmarco --out msmarco_faiss_pg
# every query answered by PostgreSQL + pgvector
.\.venv\Scripts\python.exe scripts\run_benchmark.py --dataset msmarco --backend pgvector --out msmarco_pgvector
.\.venv\Scripts\python.exe scripts\plot_results.py --out msmarco_pgvector
```

With `pgvector`, `build.csv` also reports how long PostgreSQL took to build each
shard's HNSW index. Insert latency is reported twice (`index_ms` and
`store_ms`), so storage cost never hides partitioning cost.

### Database tests

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_postgres -v
```

They check that every vector lands in its shard's database, that a shard process
killed mid-run comes back with identical answers from PostgreSQL, that queries
use pgvector's HNSW index (checked with `EXPLAIN`), and that streaming inserts
are searchable immediately.

### Docker alternative

```powershell
.\.venv\Scripts\python.exe docker\gen_compose.py --shards 4
docker compose -f docker\docker-compose.yml up -d --build
docker compose -f docker\docker-compose.yml run --rm bench python scripts/run_benchmark.py --mode external --nodes 2 4 --pg-dsn "postgresql://postgres:postgres@postgres:5432/vecshard_{shard}"
```

## Index backends

`index.backend` in `config.yaml`:

- `faiss` (default): FAISS `IndexHNSWFlat`, prebuilt wheels for Windows, macOS, Linux.
- `hnswlib`: install with `pip install hnswlib` (needs a C++ compiler on Windows if no wheel is available).
- `pgvector`: PostgreSQL + pgvector HNSW; queries are SQL (see above).
- `flat`: exact search, for tests and sanity checks only.

All vectors are L2-normalised, so inner product equals cosine similarity.

## Reproducing the experiments

Each follow-up experiment is one PowerShell script with the exact
`run_benchmark.py` flags used, writing to its own folder under `results/`.
Run them from the project folder, e.g.
`powershell -ExecutionPolicy Bypass -File scripts\exp3_eight_shards.ps1`.
They need the MS MARCO embeddings in `data/` (see [The full experiment](#the-full-experiment))
and, except where noted, the project's PostgreSQL running (`scripts\pg.py start`).

| Experiment | Script | Results folder |
|---|---|---|
| 1. Reruns of two odd results | `scripts/exp1_rerun.ps1` | `results/exp1_rerun_faiss_500k_n2/`, `results/exp1_rerun_pgvector_100k_n2/` |
| 2. Simulated network delay | `scripts/exp2_network_delay.ps1` | `results/exp2_network_delay/` |
| 3. Eight shards | `scripts/exp3_eight_shards.ps1` | `results/exp3_eight_shards/` |
| 4. Adaptive probing | `scripts/exp4_adaptive_probing.ps1` (margins from `scripts/calibrate_adaptive.py`) | `results/exp4_adaptive_probing/` |
| 5. Re-clustering after drift | `scripts/exp5_recluster.ps1` | `results/exp5_recluster/` |
| 6. Shards in Docker | `scripts/exp6_docker.ps1`, rerun `scripts/exp6b_docker_rerun_n4.ps1` (needs Docker, see `docker/DOCKER_SETUP.txt`) | `results/exp6_docker/`, `results/exp6_docker_rerun_n4/` |
| 7. First run on separate Azure machines (fixed settings, one k-means layout, 3 repeats; 7b: the same on all 1,000,000 vectors). Exploratory, not at equal recall | Azure setup scripts not published | `results/exp7_azure_real_cluster/`, `results/exp7b_azure_1m/` |
| 8. Fair comparison at equal recall | `scripts/exp8_fair_comparison.ps1` | `results/exp8_fair_comparison/` |
| 9. Careful rerun of 8 (random run order, 3 k-means layouts, cluster efSearch sweep, p up to N) | `scripts/exp9_fair_rerun.ps1` | `results/exp9_fair_rerun/` |
| 10. Experiment 9 again with the review's fixes (independent random block order saved to `block_order.csv`, 5 rounds, matching efSearch grids, no PostgreSQL, settle time, shuffled settings) | `scripts/exp10_fair_rerun.ps1 -Rounds "0,1,2,3,4" -NoReplication` | `results/exp10_fair_rerun/` |
| 11. Experiment 10 on separate Azure machines (2 and 4 shards, 5 rounds; plan in `docs/MULTIMACHINE_ANALYSIS_PLAN.md`) | `cloud/azure/exp11_run.sh` (kept outside git with the other cloud files) | `results/exp11_azure/` |

`scripts/run_all_experiments.ps1` runs experiments 2-5 one after another once
Experiment 1 has finished: it waits for `EXP1 DONE` in `results/exp1_rerun.log`,
so start Experiment 1 with its output saved to that file:
`powershell -ExecutionPolicy Bypass -File scripts\exp1_rerun.ps1 *> results\exp1_rerun.log`.

Then build the report:

```powershell
.\.venv\Scripts\python.exe scripts\report_experiments.py
```

It reads whichever experiment folders exist and writes, for each, its plots and
a `RESULTS.md`, plus all of them in order in
[`results/EXPERIMENTS.md`](results/EXPERIMENTS.md). The tables and key
findings in those reports are computed from the CSVs, so rerunning the
script after rerunning an experiment updates them too. Set `VECSHARD_RESULTS` to
point it at a different results folder.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

On macOS / Linux: `python -m unittest discover -s tests` from the project folder.
Tests that need PostgreSQL or gRPC are skipped (not failed) when those are not
available; everything else runs on synthetic data with the exact `flat` index,
so expected results are deterministic.

They check that hash and cluster-with-p=N return the exact neighbours, that
cluster at p=1 asks one shard and recall rises with p, that shards are balanced,
and that the gRPC multi-process path returns the same answers as in-process.
They also pin the CSV columns, run names and analysis numbers, so a change that
alters a result is caught (see the table in [Project layout](#project-layout)).
