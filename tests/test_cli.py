from __future__ import annotations

import json
from pathlib import Path

import pytest

from skills_trees.cli import main


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_cli_discover_json(tmp_path: Path, capsys) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "python" / "SKILL.md", "# Python")
    code = main(["discover", "--workspace", str(tmp_path), "--json"])
    assert code == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["valid_nodes"] == ["python"]
    assert set(data["tree"]["nodes_by_slug"]["python"]) == {
        "name", "slug", "path", "relative_path", "parent_slug", "metadata", "metadata_source",
        "skill_md_path", "skill_yaml_path", "references_dir", "examples_dir", "scripts_dir",
        "skill_md_body", "children", "is_valid", "validation_messages",
    }


def test_cli_validate_exit_code(tmp_path: Path, capsys) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "python" / "SKILL.md", "# Python")
    write(skills_root / "python" / "skill.yaml", "name: python\ndescription: desc\nscript_entrypoints:\n  - name: run\n    path: scripts/run.sh\n")
    code = main(["validate", "--workspace", str(tmp_path)])
    _ = capsys.readouterr()
    assert code == 1


def test_cli_context_outputs_skill_md_fallback(tmp_path: Path, capsys) -> None:
    skills_root = tmp_path / ".skills"
    write(skills_root / "python" / "SKILL.md", "# Python\n\nUse this.")
    code = main(["context", "--workspace", str(tmp_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "path: python" in out
    assert "Use this." in out


def test_cli_help(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "Discover, validate, and generate agent context" in out
    assert "discover" in out
    assert "validate" in out
    assert "context" in out


def test_cli_context_uses_frontmatter_metadata(tmp_path: Path, capsys) -> None:
    skills_root = tmp_path / ".skills"
    write(
        skills_root / "python" / "SKILL.md",
        "---\nname: python\ndescription: desc\ntags:\n  - cli\n---\n# Python\n\nUse this.\n",
    )
    code = main(["context", "--workspace", str(tmp_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "name: python" in out
    assert "description: desc" in out
    assert "# Python" not in out


def test_cli_rejects_nonexistent_workspace_without_creating_it(tmp_path: Path, capsys) -> None:
    workspace = tmp_path / "missing"

    code = main(["validate", "--workspace", str(workspace), "--json"])
    captured = capsys.readouterr()

    assert code == 2
    assert "workspace" in captured.err.lower()
    assert captured.out == ""
    assert not workspace.exists()


@pytest.mark.parametrize("exists_as_file", [False, True])
def test_explicit_skills_root_requires_a_directory(tmp_path: Path, capsys, exists_as_file: bool) -> None:
    skills_root = tmp_path / "catalog"
    if exists_as_file:
        skills_root.write_text("Example", encoding="utf-8")

    code = main(["discover", "--workspace", str(tmp_path), "--skills-root", str(skills_root)])
    captured = capsys.readouterr()

    assert code == 2
    assert "skills root" in captured.err.lower()
    assert not (tmp_path / ".skills-trees.log").exists()
