# One image for both roles: shard node and benchmark runner.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY vecshard ./vecshard
COPY scripts ./scripts
COPY config.yaml .
# Generate the gRPC stubs at build time so containers start instantly.
RUN python -c "from vecshard import rpc; rpc.load()"

ENV VECSHARD_HOST=0.0.0.0 PYTHONUNBUFFERED=1
CMD ["python", "-m", "vecshard.shard", "--shard-id", "0", "--port", "50051"]
