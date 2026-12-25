from __future__ import annotations

import json
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any

from ..context import format_agent_context_text
from ..models.discovery import AgentContextResult


def serialize_result(result: Any, output_format: str) -> str:
    if output_format == "json":
        return json.dumps(_to_plain(result), indent=2)
    if isinstance(result, AgentContextResult):
        return result.context
    return repr(result)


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
        return {key: _to_plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_plain(item) for item in value]
    return value
