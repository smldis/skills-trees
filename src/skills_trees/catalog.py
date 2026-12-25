"""Read the skills directory and build a validated catalog."""

from __future__ import annotations

import re
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from typing import Any

import yaml

from .errors import SkillsTreesError
from .models import ScriptEntrypoint, SkillMetadata, SkillNode, SkillTree, ValidationMessage

RESOURCE_DIRS = ("references", "examples", "scripts")
NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
FRONTMATTER_END = re.compile(r"^---$", re.MULTILINE)
LIST_FIELDS = (
    "tags", "when_to_use", "inputs", "workspace_globs", "evidence_patterns", "references", "exclusive_with",
)


def load_catalog(root: Path) -> SkillTree:
    nodes: dict[str, SkillNode] = {}
    roots: list[str] = []
    pending: list[tuple[Path, str | None]] = [(root, None)]
    try:
        try:
            root.lstat()
        except FileNotFoundError:
            return SkillTree([], {})
        resolved_root = root.resolve()
        while pending:
            directory, parent = pending.pop()
            entries = {entry.name: entry for entry in directory.iterdir()}
            if directory != root and "SKILL.md" in entries:
                node = _load_skill(directory, root, resolved_root, parent, entries)
                nodes[node.slug] = node
                if parent is None:
                    roots.append(node.slug)
                else:
                    nodes[parent].children.append(node.slug)
                parent = node.slug
            for name in sorted(entries, reverse=True):
                if name.startswith(".") or name == "SKILL.md" or name in RESOURCE_DIRS:
                    continue
                entry = entries[name]
                if S_ISDIR(entry.lstat().st_mode):
                    pending.append((entry, parent))
    except (OSError, RuntimeError) as exc:
        raise SkillsTreesError(f"Could not scan skills root `{root}`: {exc}") from exc

    for node in nodes.values():
        node.children.sort()
    return SkillTree(sorted(roots), nodes)


def _load_skill(
    directory: Path, root: Path, resolved_root: Path, parent: str | None, entries: dict[str, Path]
) -> SkillNode:
    messages: list[ValidationMessage] = []
    path = directory.relative_to(root)
    slug = path.as_posix()
    markdown_path = entries["SKILL.md"]
    yaml_path = entries.get("skill.yaml")
    markdown = _read_text(markdown_path, "skill_md", resolved_root, messages)
    body = markdown.strip() if markdown is not None else ""
    raw = None
    source = None
    if markdown is not None and markdown.partition("\n")[0] == "---":
        source = "frontmatter"
        remainder = markdown[4:]
        end = FRONTMATTER_END.search(remainder)
        if end is None:
            messages.append(_error("invalid_frontmatter", "Frontmatter has no closing delimiter.", markdown_path))
        else:
            body = remainder[end.end():].strip()
            raw = _read_metadata(remainder[:end.start()], markdown_path, "invalid_frontmatter", messages)

    if yaml_path is not None:
        if source == "frontmatter":
            messages.append(ValidationMessage(
                "warning", "multiple_metadata_sources",
                "Both `skill.yaml` and `SKILL.md` frontmatter are present; `skill.yaml` takes precedence.", directory,
            ))
        source = "skill_yaml"
        text = _read_text(yaml_path, "skill_yaml", resolved_root, messages)
        raw = _read_metadata(text, yaml_path, "invalid_yaml", messages) if text is not None else None

    if " " in slug:
        messages.append(_error("invalid_path", "Paths containing spaces are invalid skill nodes.", directory))

    metadata = SkillMetadata(directory.name, "")
    context_fields = {} if source is None and markdown is not None else None
    if raw is not None:
        metadata, context_fields = _validate_metadata(raw, yaml_path or markdown_path, messages)

    for name in RESOURCE_DIRS:
        resource = entries.get(name)
        if resource is not None:
            try:
                if not resource.is_dir():
                    messages.append(_error(f"invalid_{name}_dir", f"`{name}/` is not a directory.", resource))
            except OSError as exc:
                messages.append(_error(f"invalid_{name}_dir", str(exc), resource))

    scripts = entries.get("scripts")
    for entry in metadata.script_entrypoints:
        message = _check_script(directory, scripts, entry)
        if message is not None:
            messages.append(message)

    return SkillNode(
        name=metadata.name, slug=slug, path=directory, relative_path=path, parent_slug=parent,
        metadata=metadata, metadata_source=source, skill_md_path=markdown_path, skill_yaml_path=yaml_path,
        references_dir=entries.get("references"), examples_dir=entries.get("examples"), scripts_dir=scripts,
        skill_md_body=body, is_valid=all(message.level != "error" for message in messages),
        validation_messages=messages, _context_fields=context_fields,
    )


def _read_text(
    path: Path, kind: str, root: Path, messages: list[ValidationMessage],
) -> str | None:
    try:
        target = path.resolve(strict=True)
        if target.is_relative_to(root) and target.is_file():
            return target.read_text(encoding="utf-8")
        messages.append(_error(f"invalid_{kind}", f"`{path.name}` must be a file inside the skills root.", path))
    except FileNotFoundError:
        messages.append(_error(f"missing_{kind}", f"`{path.name}` could not be found.", path))
    except UnicodeDecodeError:
        messages.append(_error("invalid_encoding", f"`{path.name}` must be UTF-8.", path))
    except (OSError, RuntimeError) as exc:
        messages.append(_error(f"unreadable_{kind}", str(exc), path))
    return None


def _read_metadata(
    text: str, path: Path, code: str, messages: list[ValidationMessage],
) -> dict[str, Any] | None:
    try:
        data = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        messages.append(_error(code, f"Could not parse YAML metadata: {exc}", path))
        return None
    if data is None:
        return {}
    if isinstance(data, dict):
        return data
    messages.append(_error(code, "YAML metadata must contain a mapping.", path))
    return None


def _validate_metadata(
    raw: dict[str, Any], path: Path, messages: list[ValidationMessage],
) -> tuple[SkillMetadata, dict[str, Any] | None]:
    start = len(messages)
    scopes = raw.get("scopes", [])
    scopes_known = isinstance(scopes, list) and all(
        isinstance(scope, str) and scope and scope.strip() == scope and "," not in scope for scope in scopes
    )
    if not scopes_known:
        messages.append(_error(
            "invalid_scopes", "`scopes` must be a list of non-empty, trimmed strings without commas.", path
        ))

    directory_name = path.parent.name
    name = raw.get("name")
    if not isinstance(name, str) or not name:
        messages.append(_error("missing_name", "Metadata requires string field `name`.", path))
    else:
        if len(name) > 64:
            messages.append(_error("invalid_name", "Metadata `name` must be at most 64 characters.", path))
        if not NAME_PATTERN.fullmatch(name):
            messages.append(_error(
                "invalid_name", "Metadata `name` must use lowercase letters, numbers, and single hyphens only.", path
            ))
        if name != directory_name:
            messages.append(_error("name_mismatch", "Metadata `name` must match the skill directory name.", path))

    description = raw.get("description")
    if not isinstance(description, str) or not description.strip():
        messages.append(_error("missing_description", "Metadata requires string field `description`.", path))

    for field, expected in (("version", str), ("priority", int)):
        value = raw.get(field)
        if value is not None and type(value) is not expected:
            messages.append(_error("invalid_field_type", f"`{field}` has invalid type.", path))

    lists = {field: raw[field] for field in LIST_FIELDS if field in raw}
    for field, value in lists.items():
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            messages.append(_error("invalid_field_type", f"`{field}` must be a list of strings.", path))

    scripts = _validate_entrypoints(raw.get("script_entrypoints", []), path, messages)
    if len(messages) != start:
        metadata = SkillMetadata(directory_name, "", scopes=list(scopes) if scopes_known else [])
        return metadata, {} if scopes_known else None

    metadata = SkillMetadata(
        name=name, description=description, version=raw.get("version"), priority=raw.get("priority"),
        scopes=list(scopes), script_entrypoints=[ScriptEntrypoint(**entry) for entry in scripts],
        **{field: list(value) for field, value in lists.items()},
    )
    fields = {"name": name, "description": description, **lists}
    if "script_entrypoints" in raw:
        fields["script_entrypoints"] = scripts
    return metadata, fields


def _validate_entrypoints(
    entries: Any, path: Path, messages: list[ValidationMessage],
) -> list[dict[str, Any]]:
    if not isinstance(entries, list):
        messages.append(_error("invalid_field_type", "`script_entrypoints` must be a list.", path))
        return []
    scripts = []
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or not all(isinstance(entry.get(key), str) and entry[key].strip() for key in ("name", "path"))
            or (entry.get("description") is not None and not isinstance(entry["description"], str))
        ):
            messages.append(_error(
                "invalid_script_entrypoint",
                "Each script entrypoint requires a name and a path, with an optional string description.",
                path,
            ))
        else:
            scripts.append({key: value for key, value in entry.items() if key in ("name", "path", "description")})
    return scripts


def _check_script(directory: Path, scripts: Path | None, entry: ScriptEntrypoint) -> ValidationMessage | None:
    relative_path = Path(entry.path)
    target = directory / relative_path
    label = f"Declared script entrypoint `{entry.name}`"
    if scripts is None:
        return _error("missing_script", f"{label} requires a `scripts/` directory.", target)
    try:
        scripts_dir = directory.resolve() / "scripts"
        resolved_target = target.resolve()
        if relative_path.is_absolute() or not resolved_target.is_relative_to(scripts_dir):
            return _error("invalid_script_path", f"{label} must stay under `scripts/`.", target)
        if not S_ISREG(resolved_target.stat().st_mode):
            return _error("invalid_script_file", f"{label} must point to a file.", target)
    except (FileNotFoundError, NotADirectoryError):
        return _error("missing_script", f"{label} points to a file that does not exist.", target)
    except (OSError, RuntimeError, ValueError) as exc:
        return _error("invalid_script_file", f"Could not inspect script entrypoint `{entry.name}`. {exc}", target)
    return None


def _error(code: str, message: str, path: Path) -> ValidationMessage:
    return ValidationMessage("error", code, message, path)
