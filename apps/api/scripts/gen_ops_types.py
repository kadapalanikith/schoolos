"""Generate packages/types/src/operations.ts from the M2 Pydantic schemas.

The API's models are the single source of truth: run this after changing
app/schemas/ops.py. tests/test_m2_types_sync.py fails if the checked-in file is stale.

    uv run --no-sync python scripts/gen_ops_types.py [--check]
"""

from __future__ import annotations

import inspect
import sys
import typing
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
OUT = ROOT / "packages" / "types" / "src" / "operations.ts"

HEADER = """// GENERATED from apps/api/app/schemas/ops.py by apps/api/scripts/gen_ops_types.py.
// Do not edit by hand: change the Pydantic schema and regenerate.

"""


def _models() -> list[type[BaseModel]]:
    from app.schemas import ops

    out = []
    for name, obj in vars(ops).items():
        if (
            inspect.isclass(obj)
            and issubclass(obj, BaseModel)
            and obj.__module__ == ops.__name__
            and obj.__name__ != "Strict"
            and not name.startswith("_")
        ):
            out.append(obj)
    return out


def _aliases() -> dict[str, str]:
    from app.schemas import ops

    out = {}
    for name, obj in vars(ops).items():
        if typing.get_origin(obj) is typing.Literal:
            out[name] = " | ".join(f'"{v}"' for v in typing.get_args(obj))
    return out


def ts(schema: dict[str, Any], literal_names: dict[str, str]) -> str:
    if "$ref" in schema:
        return str(schema["$ref"]).rsplit("/", 1)[-1]
    if "anyOf" in schema:
        parts = [ts(s, literal_names) for s in schema["anyOf"]]
        return " | ".join(dict.fromkeys(parts))
    if "enum" in schema:
        lit = " | ".join(f'"{v}"' if isinstance(v, str) else str(v) for v in schema["enum"])
        for name, value in literal_names.items():
            if value == lit:
                return name
        return lit
    if "const" in schema:
        return f'"{schema["const"]}"'
    t = schema.get("type")
    if t == "string":
        return "string"
    if t in ("integer", "number"):
        return "number"
    if t == "boolean":
        return "boolean"
    if t == "null":
        return "null"
    if t == "array":
        item = ts(schema.get("items", {}), literal_names)
        return f"({item})[]" if "|" in item else f"{item}[]"
    if t == "object":
        extra = schema.get("additionalProperties")
        if isinstance(extra, dict):
            return f"Record<string, {ts(extra, literal_names)}>"
        return "Record<string, unknown>"
    return "unknown"


def render() -> str:
    literal_names = _aliases()
    from app.schemas.ops import Strict

    models = _models()
    inputs = {m.__name__ for m in models if issubclass(m, Strict)}
    _, top = models_json_schema(
        [(m, "validation" if m.__name__ in inputs else "serialization") for m in models],
        ref_template="#/$defs/{model}",
    )
    defs: dict[str, Any] = top["$defs"]
    lines = [HEADER]
    for name, value in literal_names.items():
        lines.append(f"export type {name} = {value};\n")
    lines.append("\n")
    for name in sorted(defs):
        schema = defs[name]
        if "enum" in schema:
            lines.append(f"export type {name} = {ts(schema, {})};\n\n")
            continue
        props: dict[str, Any] = schema.get("properties", {})
        # Responses always carry every field; requests may omit fields with defaults.
        required = set(schema.get("required", [])) if name in inputs else set(props)
        doc = (schema.get("description") or "").strip().splitlines()
        if doc:
            lines.append("/** " + doc[0].strip() + " */\n")
        lines.append(f"export interface {name} {{\n")
        for prop, ps in props.items():
            opt = "" if prop in required else "?"
            lines.append(f"  {prop}{opt}: {ts(ps, literal_names)};\n")
        lines.append("}\n\n")
    return "".join(lines).rstrip() + "\n"


def main() -> int:
    text = render()
    if "--check" in sys.argv:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print("operations.ts is stale; run scripts/gen_ops_types.py", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
