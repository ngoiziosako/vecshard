# VecShard double-click demonstration

These files let you demonstrate the backend without typing PowerShell commands.
They open ordinary Command Prompt windows so you can see what the project is doing.

## Recommended order

1. Double-click `1_START_DATABASE.bat`.
2. Open pgAdmin and connect to `localhost:5440` as user `postgres`, with no password.
3. Double-click `2_RUN_BACKEND_DEMO.bat`.
4. While it runs, open Task Manager and look for multiple `python.exe` processes.
5. Double-click `3_OPEN_LATEST_RESULTS.bat` after the benchmark finishes.
6. Double-click `4_OPEN_CODE.bat` to show the Python source in VS Code.
7. Double-click `5_STOP_DATABASE.bat` when the demonstration is over.

The backend demonstration uses PostgreSQL for durable storage, Python shard
processes connected by gRPC, and FAISS HNSW for vector search. A new results
folder is created every time, so existing research results are never overwritten.

## Viewing PostgreSQL in pgAdmin

Register a server with these values:

- Name: `VecShard Local`
- Host: `localhost`
- Port: `5440`
- Maintenance database: `postgres`
- Username: `postgres`
- Password: leave blank

Then open `Databases > vecshard_0 > Schemas > public > Tables >
shard_0_vectors`. Right-click the table and select `View/Edit Data > First 100
Rows`.

## Optional Docker demonstration

Open Docker Desktop and wait for the engine to say it is running. Then
double-click `6_START_DOCKER_CONTAINERS.bat`. Use Docker Desktop to view the
containers, ports, resource usage, and logs. Double-click
`7_STOP_DOCKER_CONTAINERS.bat` afterward.

The first Docker build can take several minutes and may download large images.

