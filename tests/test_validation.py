from __future__ import annotations

from pathlib import Path

import pytest

from skills_trees.api import discover_skills, generate_agent_context, validate_skills
from skills_trees.models.common import RuntimeConfig


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_validate_missing_script_entrypoint(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "python" / "SKILL.md", "# Python")
    write(
        skills_root / "python" / "skill.yaml",
        "name: python\ndescription: desc\nscript_entrypoints:\n  - name: run\n    path: scripts/run.sh\n",
    )
    discovery = discover_skills(RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    result = validate_skills(discovery, RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    assert result.invalid_nodes == ["python"]
    assert any(message.code == "missing_script" for message in result.messages)


def test_unknown_metadata_fields_are_ignored(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "python" / "SKILL.md", "# Python")
    write(skills_root / "python" / "skill.yaml", "name: python\ndescription: desc\nfoo: bar\n")
    discovery = discover_skills(RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    result = validate_skills(discovery, RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    assert result.invalid_nodes == []
    assert result.messages == []


def test_validate_frontmatter_metadata(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(
        skills_root / "python" / "SKILL.md",
        "---\nname: python\ndescription: desc\n---\n# Python\n\nUse this.\n",
    )
    discovery = discover_skills(RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    result = validate_skills(discovery, RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    assert result.invalid_nodes == []
    assert result.messages == []


def test_validate_malformed_frontmatter(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(
        skills_root / "python" / "SKILL.md",
        "---\nname: python\ndescription: [oops\n# Python\n",
    )
    discovery = discover_skills(RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    result = validate_skills(discovery, RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    assert result.invalid_nodes == ["python"]
    assert any(message.code == "invalid_frontmatter" for message in result.messages)


def test_validate_strict_name_rules(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "python" / "SKILL.md", "# Python")
    write(skills_root / "python" / "skill.yaml", "name: Python\ndescription: desc\n")
    discovery = discover_skills(RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    result = validate_skills(discovery, RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    assert result.invalid_nodes == ["python"]
    assert any(message.code == "invalid_name" for message in result.messages)


def test_warn_when_both_skill_yaml_and_frontmatter_exist(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(
        skills_root / "python" / "SKILL.md",
        "---\nname: python\ndescription: from frontmatter\n---\n# Python\n",
    )
    write(skills_root / "python" / "skill.yaml", "name: python\ndescription: from yaml\n")
    discovery = discover_skills(RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    result = validate_skills(discovery, RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    assert result.invalid_nodes == []
    assert any(message.code == "multiple_metadata_sources" and message.level == "warning" for message in result.messages)


@pytest.mark.parametrize("body", ["name: broken\ndescription: [unfinished", "- a list"])
def test_closed_invalid_frontmatter_is_not_markdown_fallback(tmp_path: Path, body: str) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "broken" / "SKILL.md", f"---\n{body}\n---\n# Broken")
    write(skills_root / "healthy" / "SKILL.md", "# Healthy sibling")
    config = RuntimeConfig(tmp_path, skills_root)
    discovery = discover_skills(config)
    context = generate_agent_context(discovery, config)

    assert discovery.valid_nodes == ["healthy"]
    assert discovery.invalid_nodes == ["broken"]
    assert [message.code for message in validate_skills(discovery, config).messages] == ["invalid_frontmatter"]
    assert context.messages == []
    assert "Healthy sibling" in context.context
    assert "# Broken" not in context.context


@pytest.mark.parametrize("source", ["skill.yaml", "SKILL.md"])
@pytest.mark.parametrize("entry", ["tags: 3", "tags: [12, false]", "priority: high", "priority: true", "script_entrypoints: 3"])
def test_bad_metadata_types_do_not_abort_discovery(tmp_path: Path, source: str, entry: str) -> None:
    skills_root = tmp_path / ".skills"
    skill_dir = skills_root / "broken"
    write(skills_root / "healthy" / "SKILL.md", "# Healthy")
    write(skill_dir / "SKILL.md", "# Broken")
    metadata = f"name: broken\ndescription: Example\n{entry}\n"
    write(skill_dir / source, f"---\n{metadata}---\n# Broken" if source == "SKILL.md" else metadata)

    discovery = discover_skills(RuntimeConfig(tmp_path, skills_root))

    assert discovery.valid_nodes == ["healthy"]
    assert discovery.invalid_nodes == ["broken"]
    message, = discovery.tree.get_node("broken").validation_messages
    assert message.code == "invalid_field_type"
    assert message.path == skill_dir / source


def test_frontmatter_closing_delimiter_at_end_of_file(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "demo" / "SKILL.md", "---\nname: demo\ndescription: Example skill\n---")

    result = discover_skills(RuntimeConfig(tmp_path, skills_root))

    assert result.valid_nodes == ["demo"]
    assert result.tree.get_node("demo").skill_md_body == ""


def test_validate_script_entrypoints_require_files_under_scripts(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    skill_dir = skills_root / "demo"
    write(skill_dir / "SKILL.md", "# Demo")
    write(skill_dir / "notes.txt", "Example, not a script")
    write(skill_dir / "scripts" / "runner.py", "# Valid script")
    (skill_dir / "scripts" / "directory").mkdir()
    (skill_dir / "scripts" / "notes-link").symlink_to(skill_dir / "notes.txt")
    write(skill_dir / "skill.yaml", """\
name: demo
description: Example skill
script_entrypoints:
  - name: runner
    path: scripts/runner.py
  - name: outside
    path: notes.txt
  - name: directory
    path: scripts/directory
  - name: link
    path: scripts/notes-link
""")

    discovery = discover_skills(RuntimeConfig(tmp_path, skills_root))

    assert discovery.invalid_nodes == ["demo"]
    issues = {message.path.name: message.code for message in discovery.tree.get_node("demo").validation_messages}
    assert issues == {
        "notes.txt": "invalid_script_path",
        "directory": "invalid_script_file",
        "notes-link": "invalid_script_path",
    }


@pytest.mark.parametrize("value", ["maina", "null", "[maina, false]", "['']", "[' maina']", "['maina,reporting']"])
def test_invalid_scope_metadata_is_only_reported_in_catalog_validation(tmp_path: Path, value: str) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "project" / "SKILL.md", "# Project")
    write(skills_root / "project" / "skill.yaml", f"name: project\ndescription: Project\nscopes: {value}\n")
    config = RuntimeConfig(tmp_path, skills_root)
    discovery = discover_skills(config)

    assert discovery.invalid_nodes == ["project"]
    assert [message.code for message in validate_skills(discovery, config).messages] == ["invalid_scopes"]
    context = generate_agent_context(discovery, config, scopes=["maina"])
    assert context.sources == []
    assert context.messages == []
