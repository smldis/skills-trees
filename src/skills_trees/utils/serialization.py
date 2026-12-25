from __future__ import annotations

import json
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any

import yaml

from ..models.discovery import AgentContextResult
from ..models.skill import SkillNode

YAML_CONTEXT_FIELDS = [
    "name",
    "description",
    "tags",
    "when_to_use",
    "inputs",
    "workspace_globs",
    "evidence_patterns",
    "references",
    "script_entrypoints",
    "exclusive_with",
]


def _to_plain(value: Any) -> Any:
    if is_dataclass(value):
        result = {}
        for field in fields(value):
            if field.name.startswith("_"):
                continue
            item = getattr(value, field.name)
            if field.metadata.get("omit_empty") and not item:
                continue
            result[field.name] = _to_plain(item)
        return result
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {k: _to_plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_plain(v) for v in value]
    return value


def serialize_result(result: Any, output_format: str) -> str:
    if output_format == "json":
        return json.dumps(_to_plain(result), indent=2, sort_keys=False)
    if isinstance(result, AgentContextResult):
        return result.context
    return repr(result)


def render_metadata_context(raw: dict[str, Any]) -> str:
    ordered = {field: raw[field] for field in YAML_CONTEXT_FIELDS if field in raw}
    if "script_entrypoints" in ordered:
        ordered["script_entrypoints"] = [
            {key: value for key, value in entry.items() if key in ("name", "path", "description")}
            for entry in ordered["script_entrypoints"]
        ]
    return yaml.safe_dump(ordered, sort_keys=False, default_flow_style=False).strip()


def format_agent_context_text(blocks: list[dict[str, str]], validation_lines: list[str]) -> str:
    lines = ["Skills", ""]
    for block in blocks:
        lines.append(f"- {block['name']}")
        lines.append(f"  path: {block['path']}")
        context_lines = block["context"].splitlines() or [""]
        if context_lines:
            lines.append(f"  context: {context_lines[0]}")
            for extra in context_lines[1:]:
                lines.append(f"    {extra}")
        lines.append("")
    lines.append("Validation")
    lines.append("")
    if validation_lines:
        lines.extend(validation_lines)
    else:
        lines.append("- none")
    return "\n".join(lines).rstrip() + "\n"


def build_agent_context_block(node: SkillNode, *, instructions: bool = False) -> dict[str, str]:
    content = node.skill_md_body
    if not instructions and node._metadata_context is not None:
        content = node._metadata_context
    return {
        "name": node.slug,
        "path": node.slug,
        "context": content,
    }
