"""Loads the generated gRPC stubs, generating them from shard.proto on first use."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

PROTO_DIR = Path(__file__).parent / "proto"
MAX_MSG = 64 * 1024 * 1024  # bulk inserts send a few MB per call
CHANNEL_OPTIONS = [
    ("grpc.max_send_message_length", MAX_MSG),
    ("grpc.max_receive_message_length", MAX_MSG),
]


def _generate() -> None:
    from grpc_tools import protoc

    rc = protoc.main([
        "grpc_tools.protoc",
        f"-I{PROTO_DIR}",
        f"--python_out={PROTO_DIR}",
        f"--grpc_python_out={PROTO_DIR}",
        str(PROTO_DIR / "shard.proto"),
    ])
    if rc != 0:
        raise RuntimeError("protoc failed to generate gRPC stubs")


def load():
    """Return (shard_pb2, shard_pb2_grpc)."""
    stub = PROTO_DIR / "shard_pb2_grpc.py"
    if not stub.exists() or stub.stat().st_mtime < (PROTO_DIR / "shard.proto").stat().st_mtime:
        _generate()  # first use, or shard.proto changed since the stubs were made
    if str(PROTO_DIR) not in sys.path:
        sys.path.insert(0, str(PROTO_DIR))  # generated code uses a flat import
    return importlib.import_module("shard_pb2"), importlib.import_module("shard_pb2_grpc")
