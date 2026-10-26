# VecShard Beginner Step-by-Step Guide

This guide assumes you are using Windows PowerShell and that the project is at:

```text
C:\path\to\project
```

The safest order is:

1. Run VecShard locally without PostgreSQL or Docker.
2. Understand one result folder.
3. Add PostgreSQL and verify durable storage.
4. Add Docker and run an isolated multi-container demonstration.
5. Use the real MS MARCO data and reproduce the research experiments.

Do not begin with Docker or PostgreSQL. They are supporting tools, not the main research idea.

## 1. Understand the project in one minute

VecShard compares two ways of dividing vectors among servers called shards.

- Hash sharding places a vector using its identifier. It balances storage, but a query must ask every shard.
- Cluster sharding places similar vectors together. A query may ask only the nearest `p` shards, which reduces communication but may miss neighbors.
- Each shard uses the same FAISS HNSW index.
- A coordinator sends a query to the selected shards over gRPC and merges their answers.
- PostgreSQL stores a durable copy of each shard's vectors. It is not required for the first run.
- Docker later puts the shards and PostgreSQL into isolated containers.

The research question is not simply “which strategy is faster?” It is:

> At the same retrieval quality, how do hash and cluster sharding compare in throughput, latency, network traffic, balance, and update cost?

## 2. Learn five terms before running anything

| Term | Plain meaning |
|---|---|
| Vector or embedding | 384 numbers representing the meaning of a passage or query. |
| Shard | One server or process holding part of the vectors. |
| HNSW | A fast approximate nearest-neighbor index inside each shard. |
| Recall@10 | How many of the true ten nearest vectors were returned. `1.0` means all ten. |
| `p` or probes | How many shards cluster routing asks for one query. Hash always asks every shard. |

## 3. Open PowerShell in the correct folder

Open PowerShell and run:

```powershell
cd "C:\path\to\project"
Get-Location
```

The printed path must end in `Distributed Database System\project`.

Confirm that this is the Git repository:

```powershell
git status
```

If Git says `not a git repository`, the terminal is in the wrong folder. Run the `cd` command again.

## 4. Protect the existing results

Use a new output name for every learning run. This guide uses names beginning with `learning_`.

Do not delete or overwrite these research folders:

```text
results\exp3_eight_shards
results\exp5_recluster
results\exp9_fair_rerun
```

Before and after a session, check:

```powershell
git status --short
```

The repository already ignores the virtual environment, local PostgreSQL installation, generated Docker Compose file, raw run files, and large NumPy data files.

## 5. Check the Python environment

The project uses its own Python environment at `.venv`. Check it:

```powershell
.\.venv\Scripts\python.exe --version
```

If that command works, continue to the next step.

If `.venv` does not exist, run the one-time setup:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

The setup creates `.venv`, installs the packages, generates the gRPC files, and runs the tests.

## 6. Run the tests before an experiment

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

A healthy checkout should finish without failures. PostgreSQL-specific tests may be skipped when PostgreSQL is not running; a skip is not a failure.

What this proves:

- vectors go to the intended shards;
- the coordinator merges top-10 answers correctly;
- gRPC and in-process execution agree;
- metrics and result file formats are stable;
- the equal-recall analysis calculations match their golden data.

## 7. Run the first safe benchmark without PostgreSQL

This is the best first demonstration because it uses synthetic data, gRPC, multiple shard processes, FAISS HNSW, both routers, and a new result folder.

```powershell
.\.venv\Scripts\python.exe scripts\run_benchmark.py --quick --no-pg --out learning_quick_01
```

Expected behavior:

1. Python creates synthetic vectors.
2. It starts two or four shard processes on local ports.
3. Hash and cluster routers place the vectors.
4. Queries travel to the shards over gRPC.
5. The coordinator merges answers and calculates recall, latency, traffic, and throughput.
6. Files are written under `results\learning_quick_01`.

This may take several minutes. Do not close the terminal while it is running.

## 8. Turn that run into plots and a summary

```powershell
.\.venv\Scripts\python.exe scripts\plot_results.py --out learning_quick_01
.\.venv\Scripts\python.exe scripts\summarize.py --out learning_quick_01
```

Open the folder:

```powershell
explorer results\learning_quick_01
```

Study these files first:

- `SUMMARY.md`: written explanation of the run;
- `summary.csv`: one row per setting;
- `throughput.csv`: queries per second;
- `build.csv`: load time and shard balance;
- `plots\`: graphs you can show in a demo.

For one hash row and one cluster row, identify:

- recall@10;
- p50 or median latency;
- p99 latency;
- throughput or QPS;
- shards contacted;
- bytes per query.

Do not claim one strategy is better until you compare it at similar recall.

## 9. Follow one query through the code

Read these files in this order:

1. `vecshard\metrics.py` — defines recall and latency statistics.
2. `vecshard\index.py` — searches a local FAISS HNSW index.
3. `vecshard\routers.py` — selects placement and query shards.
4. `vecshard\shard.py` — handles one shard's gRPC requests.
5. `vecshard\clients.py` — sends requests to shards.
6. `vecshard\coordinator.py` — fans out requests and merges answers.
7. `vecshard\cluster.py` — starts the shard processes.
8. `scripts\run_benchmark.py` — builds and measures an experiment.

You should be able to explain this sequence:

```text
query vector
  -> router chooses shards
  -> coordinator sends parallel gRPC requests
  -> each shard searches its local HNSW index
  -> coordinator removes duplicates and merges local top-10 lists
  -> metrics compare the result with exact ground truth
```

## 10. Understand PostgreSQL before installing it

PostgreSQL is a database server. In VecShard, each shard receives its own database:

```text
vecshard_0
vecshard_1
vecshard_2
vecshard_3
```

With the default `faiss` backend:

- FAISS answers search queries in memory;
- PostgreSQL stores a durable copy;
- after a shard restarts, its FAISS index can be rebuilt from PostgreSQL.

With the optional `pgvector` backend, PostgreSQL stores and searches the vectors itself.

The project uses a private PostgreSQL installation on port `5440`. It does not change a system-wide PostgreSQL installation.

## 11. Install the project's PostgreSQL

This section is optional until the local `--no-pg` run works.

The installer expects this file:

```text
.tools\micromamba.exe
```

Download the Windows 64-bit micromamba executable from its official release page, place it in the project's `.tools` folder, and rename it to `micromamba.exe` if necessary.

Then run:

```powershell
.\.venv\Scripts\python.exe scripts\pg.py install
.\.venv\Scripts\python.exe scripts\pg.py init
.\.venv\Scripts\python.exe scripts\pg.py start
.\.venv\Scripts\python.exe scripts\pg.py status
```

What the commands do:

- `install`: puts PostgreSQL 16 and pgvector in `.pgenv`;
- `init`: creates the database files under `.pg\data`;
- `start`: starts PostgreSQL on `localhost:5440`;
- `status`: prints the server version, pgvector version, and shard databases.

The connection template is already in `config.yaml`:

```text
postgresql://postgres@localhost:5440/vecshard_{shard}
```

No password is used because this is a local benchmark database listening only on localhost.

## 12. Test PostgreSQL separately

With PostgreSQL running:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_postgres -v
```

Then run a small benchmark with durable storage:

```powershell
.\.venv\Scripts\python.exe scripts\run_benchmark.py --quick --out learning_postgres_01
```

This is the same type of benchmark as before, but it no longer uses `--no-pg`.

Check the databases:

```powershell
.\.venv\Scripts\python.exe scripts\pg.py status
.\.venv\Scripts\python.exe scripts\pg.py psql
```

At the `psql` prompt, useful commands are:

```text
\l
\c vecshard_0
\dt
SELECT count(*) FROM shard_0_vectors;
\q
```

- `\l` lists databases.
- `\c` connects to one shard database.
- `\dt` lists tables.
- `SELECT count(*)` counts the stored vectors.
- `\q` exits.

Stop PostgreSQL when finished:

```powershell
.\.venv\Scripts\python.exe scripts\pg.py stop
```

After restarting the laptop, use `scripts\pg.py start` again before PostgreSQL experiments.

## 13. Understand Docker before installing it

A Docker image is a recipe for a small isolated Linux environment. A running image is called a container.

VecShard's Docker setup creates:

- one container per shard;
- one PostgreSQL plus pgvector container;
- one benchmark container;
- a private Docker network connecting them.

Docker does not change the hash or cluster algorithm. It checks whether the same behavior survives process, filesystem, CPU, and network isolation.

## 14. Install Docker Desktop on Windows

Docker is optional for the core demonstration.

1. Open PowerShell as Administrator.
2. Install Windows Subsystem for Linux:

   ```powershell
   wsl --install
   ```

3. Restart the laptop if Windows requests it.
4. Install Docker Desktop for Windows.
5. Keep “Use WSL 2 instead of Hyper-V” selected.
6. Open Docker Desktop and wait for “Engine running.”
7. Open an ordinary PowerShell window and verify:

   ```powershell
   docker version
   docker info
   docker run --rm hello-world
   ```

If `docker` is not recognized, start Docker Desktop and reopen PowerShell.

## 15. Run a small, safe Docker demonstration

Do not begin by running `scripts\exp6_docker.ps1`: that research script deliberately clears `results\exp6_docker` before reproducing Experiment 6.

Use a separate learning output instead.

Generate the Compose file:

```powershell
.\.venv\Scripts\python.exe docker\gen_compose.py --shards 4 --cpus-per-shard 1
```

Build and start the containers:

```powershell
docker compose -f docker\docker-compose.yml up -d --build
docker compose -f docker\docker-compose.yml ps
```

Run a small synthetic benchmark inside the benchmark container:

```powershell
docker compose -f docker\docker-compose.yml run --rm bench python scripts/run_benchmark.py --mode external --dataset synthetic --backend faiss --pg-dsn "postgresql://postgres:postgres@postgres:5432/vecshard_{shard}" --sizes 20000 --nodes 2 4 --strategies hash cluster --probes 1 2 3 --workloads uniform --repeats 1 --queries 100 --no-drift --out learning_docker_01
```

Shut down the containers even if the benchmark fails:

```powershell
docker compose -f docker\docker-compose.yml down
```

Create local plots and a summary:

```powershell
.\.venv\Scripts\python.exe scripts\plot_results.py --out learning_docker_01
.\.venv\Scripts\python.exe scripts\summarize.py --out learning_docker_01
```

Useful Docker commands:

```powershell
docker compose -f docker\docker-compose.yml ps
docker compose -f docker\docker-compose.yml logs --tail 100
docker stats
docker compose -f docker\docker-compose.yml down
```

The first Docker build downloads large images and takes longer than later runs.

## 16. Prepare the real MS MARCO data

The first learning run uses synthetic vectors. The research experiments use real text embeddings.

The expected files are:

```text
data\msmarco_corpus.npy
data\msmarco_queries.npy
data\msmarco_drift.npy
```

The recommended path is the supplied Kaggle notebook because a free GPU is much faster than a laptop CPU:

```text
scripts\kaggle_embed.ipynb
```

In Kaggle:

1. Create a notebook.
2. Enable a GPU T4 accelerator.
3. Enable Internet access.
4. Upload or paste the supplied notebook/script.
5. Run all cells.
6. Download the three `.npy` outputs.
7. Place them in the project's `data` folder.

Confirm them locally:

```powershell
Get-ChildItem data\msmarco_*.npy
```

These files are large and are intentionally ignored by Git.

## 17. Run a small real-data experiment before a full experiment

Start PostgreSQL, or add `--no-pg` if you only want FAISS and gRPC:

```powershell
.\.venv\Scripts\python.exe scripts\pg.py start
.\.venv\Scripts\python.exe scripts\run_benchmark.py --dataset msmarco --sizes 100000 --nodes 2 4 --strategies hash cluster --probes 1 2 3 --workloads uniform --repeats 1 --queries 200 --no-drift --out learning_msmarco_100k
```

Then:

```powershell
.\.venv\Scripts\python.exe scripts\plot_results.py --out learning_msmarco_100k
.\.venv\Scripts\python.exe scripts\summarize.py --out learning_msmarco_100k
```

Do not start a long experiment until this smaller run succeeds.

## 18. Understand the fair comparison

Cluster `p=1` may look much faster because it asks one shard. That result is not fair if its recall is much lower than hash.

The fair analysis does this:

1. Run several `efSearch` and `p` settings.
2. Build the best recall-versus-throughput curve for each strategy.
3. Interpolate throughput at exactly the same recall target.
4. Compute the cluster/hash ratio for each independent round.
5. Summarize ratios with a geometric mean and confidence interval.

Read these files:

```text
scripts\tradeoff_analysis.py
results\exp9_fair_rerun\RESULTS.md
```

The main current result is that plain clustering and hash are close at equal recall on four shards. The two- and eight-shard intervals are too wide for a strong conclusion.

## 19. Reproduce a named research experiment only after the learning runs

Each experiment has its own PowerShell script. For example:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\exp9_fair_rerun.ps1
```

However, the research scripts may use fixed output folders or clear an existing folder first. Before running one:

1. Open the `.ps1` file.
2. Find every `--out` value.
3. Look for `Remove-Item`.
4. Copy the script to a new learning filename if you want to preserve the original results.
5. Change its output folder to a new name.

Never rerun a fixed experiment script blindly when you need to preserve the earlier evidence.

## 20. What to demonstrate

A safe five-minute technical demonstration is:

1. Show the architecture diagram.
2. Run or show the command for `learning_quick_01`.
3. Explain that each shard is a separate local process using gRPC.
4. Open `summary.csv` and compare hash with cluster `p=1`.
5. Explain that lower fan-out improves speed and traffic but can reduce recall.
6. Open the equal-recall Experiment 9 figure and explain why the original raw comparison was unfair.
7. State that PostgreSQL provides durability and Docker provides stronger isolation, but neither changes the routing algorithm.

For Monday, it is more important to explain one complete query correctly than to run every infrastructure component live.

## 21. Suggested learning schedule

### Session 1 — Core system, 60 to 90 minutes

- Complete Steps 1 through 8.
- Run the no-PostgreSQL benchmark.
- Read `SUMMARY.md` and one CSV.

### Session 2 — Code path, 60 to 90 minutes

- Complete Step 9.
- Draw the query flow without looking at the guide.
- Explain hash and cluster routing aloud.

### Session 3 — PostgreSQL, 60 to 120 minutes

- Complete Steps 10 through 12.
- Run the PostgreSQL tests.
- Use `psql` to see one shard's table.

### Session 4 — Docker, 60 to 120 minutes plus installation time

- Complete Steps 13 through 15.
- Use `docker compose ps` to identify each service.
- Shut everything down when finished.

### Session 5 — Research method, 60 to 90 minutes

- Complete Steps 16 through 20.
- Explain equal-recall comparison and Experiment 9.
- Practice the demonstration.

## 22. Troubleshooting checklist

### `fatal: not a git repository`

```powershell
cd "C:\path\to\project"
git status
```

### PowerShell scripts are blocked

Use:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

### PostgreSQL is not running

```powershell
.\.venv\Scripts\python.exe scripts\pg.py start
.\.venv\Scripts\python.exe scripts\pg.py status
```

Or add `--no-pg` to a benchmark.

### A result already exists

The benchmark refuses to overwrite it. Choose a new output name:

```text
--out learning_quick_02
```

### A port is already in use

An old shard process may still be running. Close leftover Python processes from the failed run or restart the laptop.

### `docker` is not recognized

Start Docker Desktop, wait for the engine, reopen PowerShell, and run:

```powershell
docker version
```

### Docker benchmark fails

Always cleanly stop the containers:

```powershell
docker compose -f docker\docker-compose.yml down
```

Then inspect:

```powershell
docker compose -f docker\docker-compose.yml logs --tail 100
```

## 23. Final self-check

You are ready to present when you can answer these questions without reading:

1. What does the coordinator do?
2. Why does hash query every shard?
3. What does cluster probe count `p` control?
4. Why can cluster `p=1` be faster but less accurate?
5. What does recall@10 measure?
6. Why must speed be compared at equal recall?
7. What does PostgreSQL contribute?
8. What does Docker change, and what does it not change?
9. Where are experiment settings recorded?
10. Which current result is conclusive, and which comparisons remain uncertain?
