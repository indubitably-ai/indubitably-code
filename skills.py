"""Skill discovery and parsing for Claude Agent Skills.

Skills are modular SKILL.md files that extend Claude's capabilities. They follow
a progressive disclosure model:
- Level 1 (Metadata): Always loaded in system prompt (~100 tokens per skill)
- Level 2 (Instructions): Loaded when skill is invoked via the Skill tool
- Level 3 (Resources): Additional files loaded as needed by Claude
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

# Search paths for skills (in order of precedence)
DEFAULT_SKILL_PATHS: Sequence[Path] = (
    Path.cwd() / ".claude" / "skills",  # Project-level skills
    Path.home() / ".claude" / "skills",  # User-level skills
)

SKILL_FILENAME = "SKILL.md"
MAX_SKILL_BYTES = 100_000
MAX_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024

# Pattern for matching YAML frontmatter
FRONTMATTER_PATTERN = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.DOTALL)

# Reserved words that cannot appear in skill names
RESERVED_WORDS = {"anthropic", "claude"}


@dataclass(frozen=True)
class SkillMetadata:
    """Parsed skill metadata from SKILL.md frontmatter."""

    name: str
    description: str
    path: Path

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("Skill name is required")
        if len(self.name) > MAX_NAME_LENGTH:
            raise ValueError(f"Skill name exceeds {MAX_NAME_LENGTH} characters")
        if not re.match(r"^[a-z0-9-]+$", self.name):
            raise ValueError("Skill name must contain only lowercase letters, numbers, and hyphens")
        if any(word in self.name.lower() for word in RESERVED_WORDS):
            raise ValueError(f"Skill name cannot contain reserved words: {RESERVED_WORDS}")
        if not self.description:
            raise ValueError("Skill description is required")
        if len(self.description) > MAX_DESCRIPTION_LENGTH:
            raise ValueError(f"Skill description exceeds {MAX_DESCRIPTION_LENGTH} characters")


@dataclass(frozen=True)
class Skill:
    """Full skill content including metadata and instructions."""

    metadata: SkillMetadata
    instructions: str

    @property
    def name(self) -> str:
        return self.metadata.name

    @property
    def description(self) -> str:
        return self.metadata.description

    @property
    def path(self) -> Path:
        return self.metadata.path


def discover_skills(
    search_paths: Optional[Sequence[Path]] = None,
) -> Dict[str, SkillMetadata]:
    """Discover available skills from search paths.

    Returns a dictionary mapping skill names to their metadata. Skills found
    earlier in the search path take precedence over later ones.
    """
    paths = search_paths or DEFAULT_SKILL_PATHS
    skills: Dict[str, SkillMetadata] = {}

    for base_path in paths:
        if not base_path.exists() or not base_path.is_dir():
            continue

        for skill_dir in _list_skill_directories(base_path):
            skill_md_path = skill_dir / SKILL_FILENAME
            if not skill_md_path.is_file():
                continue

            try:
                metadata = parse_skill_metadata(skill_md_path)
                # Earlier paths take precedence (project before user)
                if metadata.name not in skills:
                    skills[metadata.name] = metadata
            except (ValueError, OSError):
                # Skip invalid or unreadable skills
                continue

    return skills


def _list_skill_directories(base_path: Path) -> Iterable[Path]:
    """List directories that might contain skills."""
    try:
        for entry in sorted(base_path.iterdir()):
            if entry.is_dir() and not entry.name.startswith("."):
                yield entry
    except OSError:
        return


def parse_skill_metadata(skill_md_path: Path) -> SkillMetadata:
    """Parse skill metadata from a SKILL.md file.

    Extracts the YAML frontmatter to get name and description.
    """
    content = _read_skill_file(skill_md_path)
    frontmatter = _extract_frontmatter(content)

    if not frontmatter:
        raise ValueError(f"Missing YAML frontmatter in {skill_md_path}")

    name = frontmatter.get("name")
    description = frontmatter.get("description")

    if not name:
        raise ValueError(f"Missing 'name' in frontmatter: {skill_md_path}")
    if not description:
        raise ValueError(f"Missing 'description' in frontmatter: {skill_md_path}")

    return SkillMetadata(
        name=str(name).strip(),
        description=str(description).strip(),
        path=skill_md_path.parent,
    )


def load_skill(skill_md_path: Path) -> Skill:
    """Load full skill content including instructions.

    This is called when a skill is invoked via the Skill tool.
    """
    content = _read_skill_file(skill_md_path)
    frontmatter = _extract_frontmatter(content)

    if not frontmatter:
        raise ValueError(f"Missing YAML frontmatter in {skill_md_path}")

    # Extract instructions (content after frontmatter)
    match = FRONTMATTER_PATTERN.match(content)
    instructions = content[match.end():].strip() if match else content.strip()

    metadata = SkillMetadata(
        name=str(frontmatter.get("name", "")).strip(),
        description=str(frontmatter.get("description", "")).strip(),
        path=skill_md_path.parent,
    )

    return Skill(metadata=metadata, instructions=instructions)


def _read_skill_file(path: Path) -> str:
    """Read a skill file with size limits."""
    data = path.read_bytes()
    if not data:
        raise ValueError(f"Empty skill file: {path}")
    if len(data) > MAX_SKILL_BYTES:
        data = data[:MAX_SKILL_BYTES]
    return data.decode("utf-8", errors="ignore")


def _extract_frontmatter(content: str) -> Optional[Dict[str, str]]:
    """Extract YAML frontmatter from content.

    Simple parser that handles basic key: value pairs.
    """
    match = FRONTMATTER_PATTERN.match(content)
    if not match:
        return None

    frontmatter_text = match.group(1)
    result: Dict[str, str] = {}

    for line in frontmatter_text.split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue

        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()

        # Handle quoted values
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        elif value.startswith("'") and value.endswith("'"):
            value = value[1:-1]

        if key and value:
            result[key] = value

    return result


def format_skills_for_system_prompt(skills: Dict[str, SkillMetadata]) -> str:
    """Format skill metadata for inclusion in the system prompt.

    This provides Level 1 discovery information - Claude knows each skill
    exists and when to use it, but full instructions are loaded on-demand.
    """
    if not skills:
        return ""

    lines = [
        "<available_skills>",
        "The following skills are available. Use the Skill tool to invoke a skill when relevant.",
        "",
    ]

    for name, metadata in sorted(skills.items()):
        lines.append(f"- **{name}**: {metadata.description}")

    lines.append("</available_skills>")

    return "\n".join(lines)


def list_skill_files(skill_path: Path) -> List[Path]:
    """List all files in a skill directory.

    Useful for discovering additional resources (REFERENCE.md, scripts, etc.).
    """
    if not skill_path.is_dir():
        return []

    files: List[Path] = []
    try:
        for entry in sorted(skill_path.rglob("*")):
            if entry.is_file() and not entry.name.startswith("."):
                files.append(entry)
    except OSError:
        pass

    return files


__all__ = [
    "DEFAULT_SKILL_PATHS",
    "MAX_SKILL_BYTES",
    "SKILL_FILENAME",
    "Skill",
    "SkillMetadata",
    "discover_skills",
    "format_skills_for_system_prompt",
    "list_skill_files",
    "load_skill",
    "parse_skill_metadata",
]
