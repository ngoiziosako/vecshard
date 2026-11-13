"""Start and stop a local multi-node cluster: one OS process per shard.

    with LocalCluster(n_shards=4, dim=384) as clients:
        ...  # list of GrpcShardClient, one per shard process

mode="inprocess" skips processes and gRPC entirely (handy for tests).
mode="external" connects to shards that are already running (e.g. Docker
Compose) at the addresses in VECSHARD_SHARDS="host1:port,host2:port,...",
and empties them before each run.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .clients import GrpcShardClient, LocalShardClient
from .shard import ShardCore

ROOT = Path(__file__).resolve().parent.parent


class LocalCluster:
    """N shards plus a client for each, started and stopped together.

    Use it as a context manager so shard processes are always cleaned up, even
    when a benchmark run fails half-way."""

    def __init__(self, n_shards: int, dim: int, mode: str = "grpc", base_port: int = 50051,
                 backend: str = "faiss", M: int = 16, ef_construction: int = 200,
                 ef_search: int = 64, pg_dsn: str | None = None, delay_ms: float = 0.0,
                 jitter_ms: float = 0.0, log_dir: str | Path | None = None) -> None:
        self.n, self.dim, self.mode = n_shards, dim, mode
        self.base_port, self.backend = base_port, backend
        self.M, self.efc, self.ef = M, ef_construction, ef_search
        self.pg_dsn, self.delay_ms, self.jitter_ms = pg_dsn, delay_ms, jitter_ms
        self.log_dir = Path(log_dir or ROOT / "results" / "logs")
        self.procs: list[subprocess.Popen] = []
        self._logs: list = []
        self.clients: list = []

    def _dsn(self, i: int) -> str | None:
        """'{shard}' in the DSN gives every shard its own database, like separate nodes."""
        return self.pg_dsn.format(shard=i) if self.pg_dsn else None

    def __enter__(self):
        self.start()
        return self.clients

    def __exit__(self, *exc):
        self.stop()

    def start(self) -> list:
        """Bring up the shards and return one client per shard, in shard order.

        inprocess: shards are plain Python objects in this process (fast, no network).
        external:  connect to shards already running elsewhere (VECSHARD_SHARDS) and empty them.
        grpc:      launch one `python -m vecshard.shard` process per shard on ports
                   base_port, base_port+1, ... and wait (up to 60 s) until each answers.
        Shard logs go to log_dir/shard_<i>.log (default results/logs/): look there if a shard dies."""
        if self.mode == "inprocess":
            self.clients = [LocalShardClient(i, ShardCore(i, self.dim, self.backend, self.M,
                                                          self.efc, self.ef, self._dsn(i)))
                            for i in range(self.n)]
            return self.clients

        if self.mode == "external":
            addrs = [a.strip() for a in os.environ.get("VECSHARD_SHARDS", "").split(",") if a.strip()]
            if len(addrs) < self.n:
                raise RuntimeError(f"need {self.n} shard addresses in VECSHARD_SHARDS, got {len(addrs)}")
            self.clients = [GrpcShardClient(i, addrs[i]) for i in range(self.n)]
            for c in self.clients:
                c.wait_ready(timeout=60)
                c.reset()
            return self.clients

        self.log_dir.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        # Every shard started here carries this token and reports it back, so a
        # shard left over from a crashed run (still holding the port) is never
        # mistaken for the new one.
        token = uuid.uuid4().hex
        for i in range(self.n):
            cmd = [sys.executable, "-m", "vecshard.shard", "--shard-id", str(i),
                   "--instance", token,
                   "--port", str(self.base_port + i), "--dim", str(self.dim),
                   "--backend", self.backend, "--M", str(self.M),
                   "--ef-construction", str(self.efc), "--ef-search", str(self.ef),
                   "--delay-ms", str(self.delay_ms), "--jitter-ms", str(self.jitter_ms)]
            if self.pg_dsn:
                cmd += ["--pg-dsn", self._dsn(i)]
            log = open(self.log_dir / f"shard_{i}.log", "w")
            self._logs.append(log)
            self.procs.append(subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log,
                                               stderr=subprocess.STDOUT))
        self.clients = [GrpcShardClient(i, f"127.0.0.1:{self.base_port + i}") for i in range(self.n)]
        deadline = time.time() + 60
        for c, p in zip(self.clients, self.procs):
            while True:
                if p.poll() is not None:
                    self.stop()
                    raise RuntimeError(f"shard {c.shard_id} exited; see {self.log_dir}/shard_{c.shard_id}.log")
                try:
                    c.wait_ready(timeout=2)
                    seen = c.instance()
                except Exception:
                    if time.time() > deadline:
                        self.stop()
                        raise RuntimeError(f"shard {c.shard_id} did not start in time")
                    continue
                if seen != token:
                    self.stop()
                    raise RuntimeError(
                        f"port {self.base_port + c.shard_id} is answered by a different shard "
                        f"process, not the one just started (left over from an earlier run?). "
                        f"Stop the old python processes running vecshard.shard, or use another "
                        f"base_port.")
                break
        return self.clients

    def stop(self) -> None:
        """Close every client and database connection, then end the shard processes.

        Safe to call more than once; errors while closing are ignored so that one
        broken shard cannot leave the others running."""
        for c in self.clients:
            try:
                if hasattr(c, "core"):          # in-process: close database connections
                    idx = getattr(c.core, "index", None)
                    if hasattr(idx, "close"):
                        idx.close()
                    if c.core.store is not None:
                        c.core.store.close()
                c.close()
            except Exception:
                pass
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
        for p in self.procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        for f in self._logs:
            f.close()
        self.procs, self.clients, self._logs = [], [], []
