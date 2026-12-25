from __future__ import annotations

from pathlib import Path

import pytest

from skills_trees.api import discover_skills, generate_agent_context, validate_skills
from skills_trees.models.common import RuntimeConfig


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_discover_nested_skills(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "python" / "SKILL.md", "# Python")
    write(skills_root / "python" / "pytest" / "SKILL.md", "# Pytest")
    result = discover_skills(RuntimeConfig(workspace_root=tmp_path, skills_root=skills_root))
    assert result.valid_nodes == ["python", "python/pytest"]
    assert result.tree.get_node("python").children == ["python/pytest"]


@pytest.mark.parametrize("source_type", ["skill_md", "skill_yaml", "frontmatter"])
def test_context_uses_the_validated_snapshot(tmp_path: Path, source_type: str) -> None:
    skills_root = tmp_path / ".skills"
    skill_dir = skills_root / "demo"
    skill_md = skill_dir / "SKILL.md"
    metadata = "name: demo\ndescription: Original text\ntags: []\n"
    write(skill_md, "# Original text")
    source_path = skill_md
    if source_type == "skill_yaml":
        source_path = skill_dir / "skill.yaml"
        write(source_path, metadata)
    elif source_type == "frontmatter":
        write(skill_md, f"---\n{metadata}---\n# Instructions")

    config = RuntimeConfig(tmp_path, skills_root)
    discovery = discover_skills(config)
    source_path.unlink()
    validated = validate_skills(discovery, config)
    context = generate_agent_context(discovery, config)

    assert validated.valid_nodes == ["demo"]
    assert "Original text" in context.context
    if source_type != "skill_md":
        assert "tags: []" in context.context
    source, = context.sources
    assert source.source_path == source_path
    assert source.source_type == source_type


def test_discovery_isolates_bad_markers_and_skips_directory_links(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    (skills_root / "broken" / "SKILL.md").mkdir(parents=True)
    write(skills_root / "healthy" / "SKILL.md", "# Healthy")
    (skills_root / "alias").symlink_to(skills_root / "healthy", target_is_directory=True)

    discovery = discover_skills(RuntimeConfig(tmp_path, skills_root))

    assert discovery.valid_nodes == ["healthy"]
    assert discovery.invalid_nodes == ["broken"]
    message, = discovery.tree.get_node("broken").validation_messages
    assert message.code == "invalid_skill_md"


def test_logging_failure_does_not_abort_discovery(tmp_path: Path) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "healthy" / "SKILL.md", "# Healthy")
    (tmp_path / ".skills-trees.log").mkdir()

    discovery = discover_skills(RuntimeConfig(tmp_path, skills_root))

    assert discovery.valid_nodes == ["healthy"]
    assert any(event.event_type == "skills.logging.failed" for event in discovery.logs)
