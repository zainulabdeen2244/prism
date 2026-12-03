"""Skills loader: reads skills/<name>/SKILL.md files with frontmatter.

Progressive disclosure: only the name + description catalog goes into the
system prompt; the agent pulls the full body on demand with `load_skill`.
"""

from dataclasses import dataclass
from pathlib import Path

MAX_SKILL_CHARS = 60_000  # the generative-ui reference is ~55k; must stay <= agent HISTORY_TOOL_OUTPUT_LIMIT


@dataclass
class Skill:
    name: str
    description: str
    path: Path

    def body(self) -> str:
        _, body = parse_frontmatter(self.path.read_text(encoding="utf-8"))
        return body.strip()


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Parse simple `key: value` frontmatter between leading `---` lines."""
    text = text.lstrip("﻿")
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    meta: dict[str, str] = {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return meta, "\n".join(lines[i + 1:])
        if ":" in line and not line.startswith((" ", "\t")):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip('"').strip("'")
    return {}, text  # unterminated frontmatter: treat the whole file as body


def _short(description: str, limit: int = 110) -> str:
    """The first sentence of a description, at most `limit` characters."""
    first = description.split(". ")[0].rstrip(".")
    return first if len(first) <= limit else first[: limit - 1].rsplit(" ", 1)[0] + "…"


class SkillLibrary:
    def __init__(self, root: Path):
        self.root = root
        self.skills: dict[str, Skill] = {}
        self.reload()

    def reload(self) -> None:
        self.skills.clear()
        if not self.root.is_dir():
            return
        for skill_file in sorted(self.root.glob("*/SKILL.md")):
            try:
                meta, _ = parse_frontmatter(skill_file.read_text(encoding="utf-8"))
            except OSError:
                continue
            name = meta.get("name") or skill_file.parent.name
            self.skills[name] = Skill(name, meta.get("description", ""), skill_file)

    def catalog(self, names: list[str] | None = None) -> str:
        """One short line per skill. `names` limits the list (the others can still be loaded by name)."""
        chosen = [self.skills[n] for n in names if n in self.skills] if names else list(self.skills.values())
        if not chosen:
            return "(no skills installed)"
        return "\n".join(f"- {s.name}: {_short(s.description)}" for s in chosen)

    def load(self, name: str) -> str:
        skill = self.skills.get(name)
        if skill is None:
            raise KeyError(f"Unknown skill '{name}'. Available: {', '.join(self.skills) or 'none'}")
        body = skill.body()
        if len(body) > MAX_SKILL_CHARS:
            body = body[:MAX_SKILL_CHARS] + "\n\n[...skill truncated...]"
        return body
