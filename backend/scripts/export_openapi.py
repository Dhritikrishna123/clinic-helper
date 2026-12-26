"""Export deterministic OpenAPI snapshot to contracts/openapi.json and TS types.

Usage (from repo root or backend/):
    python backend/scripts/export_openapi.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
OPENAPI_OUT = REPO_ROOT / "contracts" / "openapi.json"
TS_OUT = REPO_ROOT / "frontend" / "lib" / "api" / "generated" / "types.ts"


def build_openapi_json() -> str:
    app = create_app()
    schema = app.openapi()
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def _ts_type(prop: dict[str, Any], components: dict[str, Any]) -> str:
    if "$ref" in prop:
        return str(prop["$ref"]).rsplit("/", 1)[-1]
    if "enum" in prop:
        return " | ".join(json.dumps(v) for v in prop["enum"])
    if "anyOf" in prop:
        return " | ".join(_ts_type(item, components) for item in prop["anyOf"])
    schema_type = prop.get("type")
    if schema_type == "string":
        return "string"
    if schema_type in ("integer", "number"):
        return "number"
    if schema_type == "boolean":
        return "boolean"
    if schema_type == "null":
        return "null"
    if schema_type == "array":
        items = prop.get("items", {})
        return f"Array<{_ts_type(items, components)}>"
    if schema_type == "object":
        return "Record<string, unknown>"
    return "unknown"


def generate_ts_types(schema: dict[str, Any]) -> str:
    components = schema.get("components", {}).get("schemas", {})
    lines = [
        "// GENERATED FILE — DO NOT EDIT MANUALLY.",
        "// Regenerate via: backend/.venv/Scripts/python backend/scripts/export_openapi.py",
        "",
    ]
    for name in sorted(components.keys()):
        defn = components[name]
        props = defn.get("properties", {})
        required = set(defn.get("required", []))
        lines.append(f"export interface {name} {{")
        for prop_name in sorted(props.keys()):
            optional = "" if prop_name in required else "?"
            ts_t = _ts_type(props[prop_name], components)
            lines.append(f"  {prop_name}{optional}: {ts_t};")
        lines.append("}")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    openapi_text = build_openapi_json()
    schema = json.loads(openapi_text)
    ts_text = generate_ts_types(schema)

    OPENAPI_OUT.parent.mkdir(parents=True, exist_ok=True)
    OPENAPI_OUT.write_text(openapi_text, encoding="utf-8")

    TS_OUT.parent.mkdir(parents=True, exist_ok=True)
    TS_OUT.write_text(ts_text, encoding="utf-8")
    print(f"Wrote {OPENAPI_OUT} and {TS_OUT}")


if __name__ == "__main__":
    main()
