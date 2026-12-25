"""Select skills from a catalog snapshot and render their agent context."""

from __future__ import annotations

from typing import Any

import yaml

from .models import AgentContextResult, AgentContextSource, SkillTree, ValidationMessage

CONTEXT_FIELDS = (
    "name", "description", "tags", "when_to_use", "inputs", "workspace_globs", "evidence_patterns",
    "references", "script_entrypoints", "exclusive_with",
)


def build_context(tree: SkillTree, scopes: set[str], *, instructions: bool) -> AgentContextResult:
    blocks: list[dict[str, str]] = []
    sources: list[AgentContextSource] = []
    messages: list[ValidationMessage] = []
    validation_lines: list[str] = []
    # Eligible nodes remember the first invalid skill in their chain, if any.
    eligible: dict[str | None, str | None] = {None: None}

    for node in tree.iter_preorder():
        fields = node._context_fields
        if fields is None or node.parent_slug not in eligible:
            continue
        if node.metadata.scopes and scopes.isdisjoint(node.metadata.scopes):
            continue

        invalid_ancestor = eligible[node.parent_slug]
        eligible[node.slug] = invalid_ancestor or (None if node.is_valid else node.slug)
        node_messages = node.validation_messages
        if node.is_valid and invalid_ancestor is not None:
            node_messages = [*node_messages, ValidationMessage(
                "error", "invalid_ancestor", f"Requires skill `{invalid_ancestor}`, which failed validation.", node.path
            )]
        elif node.is_valid:
            content = node.skill_md_body
            source_type = "skill_md" if instructions else node.metadata_source or "skill_md"
            source_path = node.skill_md_path
            if fields and not instructions:
                content = render_metadata_context(fields)
            if source_type == "skill_yaml" and node.skill_yaml_path is not None:
                source_path = node.skill_yaml_path
            blocks.append({"name": node.slug, "path": node.slug, "context": content})
            sources.append(AgentContextSource(node.slug, source_type, source_path))

        for message in node_messages:
            messages.append(message)
            path = message.path if message.path is not None else node.slug
            validation_lines.append(f"- {message.level}: `{path}` -> {message.message}")

    return AgentContextResult(format_agent_context_text(blocks, validation_lines), sources, messages)


def render_metadata_context(fields: dict[str, Any]) -> str:
    ordered = {key: fields[key] for key in CONTEXT_FIELDS if key in fields}
    return yaml.safe_dump(ordered, sort_keys=False, default_flow_style=False).strip()


def format_agent_context_text(blocks: list[dict[str, str]], validation_lines: list[str]) -> str:
    lines = ["Skills", ""]
    for block in blocks:
        first, *rest = block["context"].splitlines() or [""]
        lines.extend((f"- {block['name']}", f"  path: {block['path']}", f"  context: {first}"))
        lines.extend(f"    {line}" for line in rest)
        lines.append("")
    lines.extend(("Validation", ""))
    lines.extend(validation_lines or ["- none"])
    return "\n".join(lines).rstrip() + "\n"
