from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .validation import ValidationMessage


@dataclass(slots=True)
class ScriptEntrypoint:
    name: str
    path: str
    description: str | None = None


@dataclass(slots=True)
class SkillMetadata:
    name: str
    description: str
    version: str | None = None
    tags: list[str] = field(default_factory=list)
    when_to_use: list[str] = field(default_factory=list)
    priority: int | None = None
    inputs: list[str] = field(default_factory=list)
    workspace_globs: list[str] = field(default_factory=list)
    evidence_patterns: list[str] = field(default_factory=list)
    script_entrypoints: list[ScriptEntrypoint] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    exclusive_with: list[str] = field(default_factory=list)
    scopes: list[str] = field(default_factory=list, metadata={"omit_empty": True})


@dataclass(slots=True)
class SkillNode:
    name: str
    slug: str
    path: Path
    relative_path: Path
    parent_slug: str | None
    metadata: SkillMetadata
    metadata_source: str | None
    skill_md_path: Path
    skill_yaml_path: Path | None
    references_dir: Path | None
    examples_dir: Path | None
    scripts_dir: Path | None
    skill_md_body: str = ""
    children: list[str] = field(default_factory=list)
    is_valid: bool = True
    validation_messages: list[ValidationMessage] = field(default_factory=list)
    # None means visibility is unknown. An empty mapping uses the Markdown body.
    _context_fields: dict[str, Any] | None = field(default_factory=dict, kw_only=True, repr=False, compare=False)


@dataclass(slots=True)
class SkillTree:
    root_nodes: list[str]
    nodes_by_slug: dict[str, SkillNode]

    def get_node(self, slug: str) -> SkillNode:
        return self.nodes_by_slug[slug]

    def get_descendants(self, slug: str) -> list[SkillNode]:
        pending = list(reversed(self.get_node(slug).children))
        results: list[SkillNode] = []
        while pending:
            child = self.get_node(pending.pop())
            results.append(child)
            pending.extend(reversed(child.children))
        return results

    def get_path(self, slug: str) -> list[SkillNode]:
        parts: list[SkillNode] = []
        current = self.get_node(slug)
        while True:
            parts.append(current)
            if current.parent_slug is None:
                break
            current = self.get_node(current.parent_slug)
        return list(reversed(parts))

    def iter_preorder(self) -> list[SkillNode]:
        pending = sorted(self.root_nodes, reverse=True)
        ordered: list[SkillNode] = []
        while pending:
            node = self.get_node(pending.pop())
            ordered.append(node)
            pending.extend(sorted(node.children, reverse=True))
        return ordered
