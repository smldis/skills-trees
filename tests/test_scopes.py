from __future__ import annotations

import json
from pathlib import Path

import pytest

from skills_trees import discover_skills, generate_agent_context, validate_skills
from skills_trees.models.common import RuntimeConfig
from skills_trees.utils.serialization import serialize_result


def make_skill(root: Path, slug: str, metadata: str | None = None) -> Path:
    path = root / slug
    path.mkdir(parents=True, exist_ok=True)
    (path / "SKILL.md").write_text(f"# Instructions for {slug}\n", encoding="utf-8")
    if metadata is not None:
        (path / "skill.yaml").write_text(f"name: {path.name}\n{metadata}", encoding="utf-8")
    return path


@pytest.mark.parametrize(("scopes", "expected"), [
    ([], ["projects", "shared"]),
    (["reporting"], ["projects", "shared"]),
    (["maintenance"], ["projects", "projects/maina", "projects/maina/data", "shared"]),
    (["maina", "reporting"], ["projects", "projects/maina", "projects/maina/data", "projects/maina/report", "shared"]),
])
def test_scope_selection_requires_a_match_at_every_level(
    tmp_path: Path, scopes: list[str], expected: list[str]
) -> None:
    root = tmp_path / ".skills"
    make_skill(root, "projects")
    make_skill(root, "projects/maina", "description: Maina\nscopes: [maina, maintenance]\n")
    make_skill(root, "projects/maina/data")
    make_skill(root, "projects/maina/report", "description: Reports\nscopes: [reporting]\n")
    make_skill(root, "projects/other", "description: Other project\nscopes: [other]\n")
    make_skill(root, "shared", "description: Shared skill\ntags: [python]\nscopes: []\n")
    config = RuntimeConfig(tmp_path, root)
    discovery = discover_skills(config)
    context = generate_agent_context(discovery, config, scopes=scopes)

    assert [source.slug for source in context.sources] == expected
    assert "tags:" in context.context and "- python" in context.context
    assert "projects/other" not in context.context
    assert "other" not in serialize_result(context, "json")
    assert "projects/other" in discovery.valid_nodes
    tree = json.loads(serialize_result(discovery, "json"))["tree"]["nodes_by_slug"]
    assert tree["projects/maina"]["metadata"]["scopes"] == ["maina", "maintenance"]


def test_context_reports_visible_errors_and_blocks_an_invalid_parent_branch(tmp_path: Path) -> None:
    root = tmp_path / ".skills"
    make_skill(root, "maina", "scopes: [maina]\n")  # The missing description invalidates the parent.
    make_skill(root, "maina/data")
    make_skill(root, "other", "scopes: [other]\n")
    make_skill(root, "shared")
    config = RuntimeConfig(tmp_path, root)
    discovery = discover_skills(config)
    context = generate_agent_context(discovery, config, scopes=["maina"])

    assert [source.slug for source in context.sources] == ["shared"]
    assert [message.code for message in context.messages] == ["missing_description", "invalid_ancestor"]
    assert "other" not in serialize_result(context, "json")
    assert validate_skills(discovery, config).invalid_nodes == ["maina", "other"]


def test_scoped_instructions_use_the_discovery_snapshot(tmp_path: Path) -> None:
    root = tmp_path / ".skills"
    path = make_skill(root, "maina", "description: Maina\nscopes: [maina]\n")
    config = RuntimeConfig(tmp_path, root)
    discovery = discover_skills(config)
    (path / "SKILL.md").write_text("# Changed after discovery\n", encoding="utf-8")
    (path / "skill.yaml").unlink()

    context = generate_agent_context(discovery, config, scopes=["maina"], instructions=True)

    assert "Instructions for maina" in context.context
    assert "Changed after discovery" not in context.context
    assert [source.source_path for source in context.sources] == [path / "SKILL.md"]
