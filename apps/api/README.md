# SchoolOS API

FastAPI + SQLAlchemy 2 (async) + PostgreSQL + Redis. Dependencies are managed with [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                   # install
cp .env.example .env                      # configure
uv run alembic upgrade head               # migrate (needs PostgreSQL, see infrastructure/docker)
uv run uvicorn app.main:app --reload      # http://localhost:8000/docs
uv run pytest                             # tests (DB tests skip without PostgreSQL)
uv run ruff check . && uv run ruff format --check . && uv run mypy app
```

See `docs/ARCHITECTURE.md` and `docs/DATABASE_DESIGN.md` at the repo root.
