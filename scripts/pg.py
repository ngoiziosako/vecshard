"""Run a private PostgreSQL + pgvector cluster for this project (no admin rights needed).

    python scripts/pg.py install   # one time: PostgreSQL 16 + pgvector from conda-forge into .pgenv
    python scripts/pg.py init      # one time: create the data directory .pg/data
    python scripts/pg.py start     # start the server on localhost:5440
    python scripts/pg.py status    # is it up? is pgvector available? which shard databases exist?
    python scripts/pg.py psql      # open a SQL prompt
    python scripts/pg.py stop

The cluster lives entirely inside the project folder (.pgenv = binaries,
.pg/data = data, .pg/server.log = log). It listens only on localhost and
trusts local connections, so no password is needed and nothing outside the
project is changed. Shards use DSN postgresql://postgres@localhost:5440/vecshard_{shard}.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_CANDIDATES = [ROOT / ".pgenv", ROOT / ".tools" / "mamba" / "envs" / ".pgenv"]
DATA = ROOT / ".pg" / "data"
LOG = ROOT / ".pg" / "server.log"
PORT = int(os.environ.get("VECSHARD_PG_PORT", "5440"))
WIN = os.name == "nt"


def bindir() -> Path:
    for env in ENV_CANDIDATES:
        b = env / ("Library/bin" if WIN else "bin")
        if (b / ("pg_ctl.exe" if WIN else "pg_ctl")).exists():
            return b
    found = shutil.which("pg_ctl")  # fall back to a PostgreSQL already on PATH
    if found:
        return Path(found).parent
    sys.exit("PostgreSQL binaries not found. Run: python scripts/pg.py install")


def tool(name: str) -> str:
    return str(bindir() / (name + (".exe" if WIN else "")))


def run(cmd: list[str], **kw) -> int:
    print("$", " ".join(cmd))
    return subprocess.call(cmd, **kw)


def install(_) -> None:
    exe = ROOT / ".tools" / ("micromamba.exe" if WIN else "micromamba")
    if not exe.exists():
        sys.exit(f"{exe} not found. Download micromamba from "
                 "https://github.com/mamba-org/micromamba-releases/releases into .tools/ first.")
    env = dict(os.environ, MAMBA_ROOT_PREFIX=str(ROOT / ".tools" / "mamba"))
    sys.exit(run([str(exe), "create", "-y", "-p", str(ENV_CANDIDATES[0]), "-c", "conda-forge",
                  "postgresql=16", "pgvector=0.8.6"], env=env))  # ENV_CANDIDATES[0], absolute path


def init(_) -> None:
    if (DATA / "PG_VERSION").exists():
        print("already initialised:", DATA)
        return
    DATA.parent.mkdir(parents=True, exist_ok=True)
    rc = run([tool("initdb"), "-D", str(DATA), "-U", "postgres", "--auth=trust",
              "--encoding=UTF8", "--locale=C"])
    if rc:
        sys.exit(rc)
    with open(DATA / "postgresql.conf", "a") as f:
        f.write(f"""
# --- vecshard settings ---
port = {PORT}
listen_addresses = 'localhost'
max_connections = 100
shared_buffers = 1GB
maintenance_work_mem = 1GB
work_mem = 64MB
max_parallel_maintenance_workers = 2
synchronous_commit = off        # benchmark data, not bank records: faster bulk loads
""")
    print("initialised", DATA)


def start(_) -> None:
    if not (DATA / "PG_VERSION").exists():
        init(None)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    flags = 0
    if WIN:  # detach so the server outlives this console and does not hold its handles
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    rc = subprocess.call([tool("pg_ctl"), "-D", str(DATA), "-l", str(LOG), "-w", "-t", "60", "start"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=flags)
    if rc:
        print(open(LOG).read()[-2000:] if LOG.exists() else "")
        sys.exit(f"pg_ctl start failed ({rc}); see {LOG}")
    status(None)


def stop(_) -> None:
    run([tool("pg_ctl"), "-D", str(DATA), "-m", "fast", "stop"])


def status(_) -> None:
    rc = subprocess.call([tool("pg_isready"), "-h", "localhost", "-p", str(PORT)])
    if rc:
        sys.exit("server is not running. Start it with: python scripts/pg.py start")
    q = ("SELECT version();"
         "SELECT 'pgvector ' || coalesce((SELECT default_version FROM pg_available_extensions "
         "WHERE name='vector'), 'NOT available');"
         "SELECT 'databases: ' || coalesce(string_agg(datname, ', ' ORDER BY datname), '(none yet)') "
         "FROM pg_database WHERE datname LIKE 'vecshard%';")
    subprocess.call([tool("psql"), "-h", "localhost", "-p", str(PORT), "-U", "postgres", "-At",
                     "-c", q])
    print(f"DSN for config.yaml: postgresql://postgres@localhost:{PORT}/vecshard_{{shard}}")


def psql(a) -> None:
    sys.exit(run([tool("psql"), "-h", "localhost", "-p", str(PORT), "-U", "postgres",
                  "-d", a.db]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in [("install", install), ("init", init), ("start", start), ("stop", stop),
                     ("status", status)]:
        sub.add_parser(name).set_defaults(fn=fn)
    p = sub.add_parser("psql")
    p.add_argument("--db", default="postgres")
    p.set_defaults(fn=psql)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
