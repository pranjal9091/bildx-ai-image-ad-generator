# BILDX AI — Backend Engine

FastAPI backend engine providing high-reliability asynchronous ad generation, SQLite persistence, and SSRF security.

## Setup & Execution

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -e ".[dev]"
pytest
uvicorn app.main:app --reload --port 8000
```
