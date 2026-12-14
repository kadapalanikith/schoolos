"""The shared TypeScript types are generated from the API's Pydantic schemas; a stale
file means web/mobile would compile against a contract the server no longer honours."""

import importlib.util
from pathlib import Path


def test_operations_ts_matches_the_api_schemas() -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "gen_ops_types.py"
    spec = importlib.util.spec_from_file_location("gen_ops_types", script)
    assert spec and spec.loader
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    current = gen.OUT.read_text(encoding="utf-8")
    assert current == gen.render(), "operations.ts is stale: run scripts/gen_ops_types.py"
