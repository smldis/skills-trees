from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from ..models.skill import SkillMetadata, SkillNode, SkillTree
from ..models.validation import ValidationMessage
from .validator import SkillValidator


class SkillParser:
    def __init__(self, skills_root: Path) -> None:
        self.skills_root = skills_root
        self.resolved_root = skills_root.resolve()
        self.validator = SkillValidator()

    def parse_node(self, path: Path, parent_slug: str | None) -> SkillNode:
        relative_path = path.relative_to(self.skills_root)
        messages: list[ValidationMessage] = []
        try:
            entries = {entry.name: entry for entry in path.iterdir()}
        except OSError as exc:
            entries = {}
            messages.append(ValidationMessage("error", "unreadable_skill", str(exc), path))
        node = SkillNode(
            name=path.name,
            slug=relative_path.as_posix(),
            path=path,
            relative_path=relative_path,
            parent_slug=parent_slug,
            metadata=SkillMetadata(name=path.name, description=""),
            metadata_source=None,
            skill_md_path=path / "SKILL.md",
            skill_yaml_path=entries.get("skill.yaml"),
            references_dir=entries.get("references"),
            examples_dir=entries.get("examples"),
            scripts_dir=entries.get("scripts"),
            validation_messages=messages,
        )
        raw_metadata = self._load_metadata(node)
        return self.validator.validate(node, raw_metadata)

    def parse_metadata(self, path: Path) -> tuple[SkillMetadata, str | None, str]:
        node = self.parse_node(path, parent_slug=None)
        return node.metadata, node.metadata_source, node.skill_md_body

    def _load_metadata(self, node: SkillNode) -> dict[str, Any] | None:
        markdown = self._read_file(node.skill_md_path, "skill_md", node.validation_messages)
        frontmatter = None
        if markdown is not None:
            node.skill_md_body = markdown.strip()
            if markdown.partition("\n")[0] == "---":
                node.metadata_source = "frontmatter"
                remainder = markdown[4:]
                closing = re.search(r"^---$", remainder, re.MULTILINE)
                if closing is None:
                    node.validation_messages.append(ValidationMessage(
                        "error", "invalid_frontmatter", "Frontmatter has no closing delimiter.", node.skill_md_path
                    ))
                else:
                    node.skill_md_body = remainder[closing.end():].strip()
                    frontmatter = self._load_yaml(
                        remainder[:closing.start()], node.skill_md_path, "invalid_frontmatter", node.validation_messages
                    )

        if node.skill_yaml_path is None:
            node._scopes_known = markdown is not None and (node.metadata_source is None or frontmatter is not None)
            return frontmatter
        if node.metadata_source == "frontmatter":
            node.validation_messages.append(ValidationMessage(
                "warning", "multiple_metadata_sources",
                "Both `skill.yaml` and `SKILL.md` frontmatter are present; `skill.yaml` takes precedence.", node.path,
            ))
        node.metadata_source = "skill_yaml"
        text = self._read_file(node.skill_yaml_path, "skill_yaml", node.validation_messages)
        metadata = None
        if text is not None:
            metadata = self._load_yaml(text, node.skill_yaml_path, "invalid_yaml", node.validation_messages)
        node._scopes_known = metadata is not None
        return metadata

    def _read_file(self, path: Path, kind: str, messages: list[ValidationMessage]) -> str | None:
        try:
            resolved_path = path.resolve(strict=True)
            if not resolved_path.is_relative_to(self.resolved_root) or not resolved_path.is_file():
                messages.append(ValidationMessage(
                    "error", f"invalid_{kind}", f"`{path.name}` must be a file inside the skills root.", path
                ))
                return None
            return resolved_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            messages.append(ValidationMessage("error", f"missing_{kind}", f"`{path.name}` could not be found.", path))
        except UnicodeDecodeError:
            messages.append(ValidationMessage("error", "invalid_encoding", f"`{path.name}` must be UTF-8.", path))
        except (OSError, RuntimeError) as exc:
            messages.append(ValidationMessage("error", f"unreadable_{kind}", str(exc), path))
        return None

    def _load_yaml(
        self, text: str, path: Path, code: str, messages: list[ValidationMessage]
    ) -> dict[str, Any] | None:
        try:
            loaded = yaml.safe_load(text)
        except (yaml.YAMLError, ValueError, RecursionError) as exc:
            messages.append(ValidationMessage("error", code, f"Could not parse YAML metadata: {exc}", path))
            return None
        if loaded is None:
            return {}
        if not isinstance(loaded, dict):
            messages.append(ValidationMessage("error", code, "YAML metadata must contain a mapping.", path))
            return None
        return loaded

    def build_tree(self, nodes: list[SkillNode]) -> SkillTree:
        by_slug = {node.slug: node for node in nodes}
        root_nodes: list[str] = []
        for node in nodes:
            parent_slug = self._find_parent_slug(node.slug, by_slug)
            node.parent_slug = parent_slug
            if parent_slug is None:
                root_nodes.append(node.slug)
            else:
                by_slug[parent_slug].children.append(node.slug)
        for node in nodes:
            node.children.sort()
        root_nodes.sort()
        return SkillTree(root_nodes=root_nodes, nodes_by_slug=by_slug)

    def _find_parent_slug(self, slug: str, by_slug: dict[str, SkillNode]) -> str | None:
        parts = slug.split("/")
        while len(parts) > 1:
            parts.pop()
            candidate = "/".join(parts)
            if candidate in by_slug:
                return candidate
        return None
