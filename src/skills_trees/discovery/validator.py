from __future__ import annotations

import re
from pathlib import Path
from stat import S_ISREG
from typing import Any

from ..models.skill import ScriptEntrypoint, SkillMetadata, SkillNode, SkillTree
from ..models.validation import ValidationMessage, ValidationResult
from ..utils.serialization import render_metadata_context

NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
STRING_LIST_FIELDS = (
    "tags",
    "when_to_use",
    "inputs",
    "workspace_globs",
    "evidence_patterns",
    "references",
    "exclusive_with",
)


class SkillValidator:
    def validate(self, node: SkillNode, raw_metadata: dict[str, Any] | None = None) -> SkillNode:
        messages = node.validation_messages
        if " " in node.slug:
            messages.append(self._error("invalid_path", "Paths containing spaces are invalid skill nodes.", node.path))
        if raw_metadata is not None:
            source_path = node.skill_yaml_path or node.skill_md_path
            scopes = raw_metadata.get("scopes", [])
            if isinstance(scopes, list) and all(
                isinstance(scope, str) and scope and scope.strip() == scope and "," not in scope for scope in scopes
            ):
                node.metadata.scopes = scopes
            else:
                node._scopes_known = False
                messages.append(self._error(
                    "invalid_scopes", "`scopes` must be a list of non-empty, trimmed strings without commas.", source_path
                ))
            metadata_errors = self._metadata_errors(raw_metadata, node.path.name, source_path)
            messages.extend(metadata_errors)
            if node._scopes_known and not metadata_errors:
                node.metadata = self._build_metadata(raw_metadata)
                node.name = node.metadata.name
                node._metadata_context = render_metadata_context(raw_metadata)

        for dirname, path in (
            ("references", node.references_dir),
            ("examples", node.examples_dir),
            ("scripts", node.scripts_dir),
        ):
            if path is not None:
                try:
                    if not path.is_dir():
                        messages.append(self._error(f"invalid_{dirname}_dir", f"`{dirname}/` is not a directory.", path))
                except OSError as exc:
                    messages.append(self._error(f"invalid_{dirname}_dir", str(exc), path))

        for entry in node.metadata.script_entrypoints:
            error = self._script_error(node, entry)
            if error is not None:
                messages.append(error)
        node.is_valid = not any(message.level == "error" for message in messages)
        return node

    def validate_tree(self, tree: SkillTree) -> list[ValidationMessage]:
        return [message for node in tree.iter_preorder() for message in node.validation_messages]

    def build_result(self, tree: SkillTree) -> ValidationResult:
        nodes = tree.iter_preorder()
        return ValidationResult(
            valid_nodes=[node.slug for node in nodes if node.is_valid],
            invalid_nodes=[node.slug for node in nodes if not node.is_valid],
            messages=[message for node in nodes for message in node.validation_messages],
        )

    def _metadata_errors(self, raw: dict[str, Any], directory_name: str, path: Path) -> list[ValidationMessage]:
        errors = []
        name = raw.get("name")
        if not isinstance(name, str) or not name:
            errors.append(self._error("missing_name", "Metadata requires string field `name`.", path))
        else:
            if len(name) > 64:
                errors.append(self._error("invalid_name", "Metadata `name` must be at most 64 characters.", path))
            if not NAME_PATTERN.fullmatch(name):
                errors.append(self._error(
                    "invalid_name", "Metadata `name` must use lowercase letters, numbers, and single hyphens only.", path
                ))
            if name != directory_name:
                errors.append(self._error("name_mismatch", "Metadata `name` must match the skill directory name.", path))

        description = raw.get("description")
        if not isinstance(description, str) or not description.strip():
            errors.append(self._error("missing_description", "Metadata requires string field `description`.", path))

        for field, expected in (("version", str), ("priority", int)):
            value = raw.get(field)
            if value is not None and type(value) is not expected:
                errors.append(self._error("invalid_field_type", f"`{field}` has invalid type.", path))

        for field in STRING_LIST_FIELDS:
            if field in raw:
                value = raw[field]
                if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                    errors.append(self._error("invalid_field_type", f"`{field}` must be a list of strings.", path))

        entries = raw.get("script_entrypoints", [])
        if not isinstance(entries, list):
            errors.append(self._error("invalid_field_type", "`script_entrypoints` must be a list.", path))
        else:
            for entry in entries:
                if (
                    not isinstance(entry, dict)
                    or not isinstance(entry.get("name"), str)
                    or not entry["name"].strip()
                    or not isinstance(entry.get("path"), str)
                    or not entry["path"].strip()
                    or (entry.get("description") is not None and not isinstance(entry["description"], str))
                ):
                    errors.append(self._error(
                        "invalid_script_entrypoint",
                        "Each script entrypoint requires a name and a path, with an optional string description.",
                        path,
                    ))
        return errors

    def _build_metadata(self, raw: dict[str, Any]) -> SkillMetadata:
        return SkillMetadata(
            name=raw["name"],
            description=raw["description"],
            version=raw.get("version"),
            priority=raw.get("priority"),
            scopes=raw.get("scopes", []),
            script_entrypoints=[
                ScriptEntrypoint(entry["name"], entry["path"], entry.get("description"))
                for entry in raw.get("script_entrypoints", [])
            ],
            **{field: raw[field] for field in STRING_LIST_FIELDS if field in raw},
        )

    def _script_error(self, node: SkillNode, entry: ScriptEntrypoint) -> ValidationMessage | None:
        relative_path = Path(entry.path)
        target = node.path / relative_path
        label = f"Declared script entrypoint `{entry.name}`"
        if node.scripts_dir is None:
            return self._error("missing_script", f"{label} requires a `scripts/` directory.", target)
        try:
            scripts_dir = node.path.resolve() / "scripts"
            resolved_target = target.resolve()
            if relative_path.is_absolute() or not resolved_target.is_relative_to(scripts_dir):
                return self._error("invalid_script_path", f"{label} must stay under `scripts/`.", target)
            if not S_ISREG(resolved_target.stat().st_mode):
                return self._error("invalid_script_file", f"{label} must point to a file.", target)
        except (FileNotFoundError, NotADirectoryError):
            return self._error("missing_script", f"{label} points to a file that does not exist.", target)
        except (OSError, RuntimeError, ValueError) as exc:
            return self._error("invalid_script_file", f"Could not inspect script entrypoint `{entry.name}`. {exc}", target)
        return None

    def _error(self, code: str, message: str, path: Path) -> ValidationMessage:
        return ValidationMessage(level="error", code=code, message=message, path=path)
