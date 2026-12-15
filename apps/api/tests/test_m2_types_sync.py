"""The shared TypeScript types are generated from the API's Pydantic schemas; a stale
file means web/mobile would compile against a contract the server no longer honours."""

import importlib.util
import re
from pathlib import Path
from types import ModuleType


def _generator() -> ModuleType:
    script = Path(__file__).resolve().parents[1] / "scripts" / "gen_ops_types.py"
    spec = importlib.util.spec_from_file_location("gen_ops_types", script)
    assert spec and spec.loader
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    return gen


def test_operations_ts_matches_the_api_schemas() -> None:
    gen = _generator()
    for module, path in gen.OUTPUTS.items():
        assert path.read_text(encoding="utf-8") == gen.render(module), (
            f"{path.name} is stale: run scripts/gen_ops_types.py"
        )


def test_no_type_name_is_exported_twice() -> None:
    """`export *` silently drops a name that two files share."""
    pattern = re.compile(r"^export (?:type|interface|const|function) (\w+)", re.M)
    names = [
        n
        for f in _generator().SRC.glob("*.ts")
        if f.name != "index.ts"
        for n in pattern.findall(f.read_text(encoding="utf-8"))
    ]
    assert sorted({n for n in names if names.count(n) > 1}) == []
