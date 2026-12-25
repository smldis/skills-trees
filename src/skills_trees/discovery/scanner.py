from __future__ import annotations

from pathlib import Path
from stat import S_ISDIR

from ..errors import SkillsTreesError


class SkillScanner:
    def scan(self, skills_root: Path) -> list[Path]:
        found: list[Path] = []
        pending = [skills_root]
        try:
            try:
                skills_root.lstat()
            except FileNotFoundError:
                return found
            while pending:
                current = pending.pop()
                for child in current.iterdir():
                    if child.name == "SKILL.md":
                        if current != skills_root:
                            found.append(current)
                    elif child.name not in {"references", "examples", "scripts"} and not child.name.startswith("."):
                        if S_ISDIR(child.lstat().st_mode):
                            pending.append(child)
        except OSError as exc:
            raise SkillsTreesError(f"Could not scan skills root `{skills_root}`: {exc}") from exc
        return sorted(found)
