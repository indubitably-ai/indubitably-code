"""Skill tool for invoking Claude Agent Skills.

The Skill tool loads full skill instructions when invoked, implementing
Level 2 of the progressive disclosure model. Claude uses this tool when
a task matches a skill's description from the system prompt.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from skills import SKILL_FILENAME, discover_skills, list_skill_files, load_skill
from tools.handler import ToolOutput


class SkillInput(BaseModel):
    """Input schema for the Skill tool."""

    model_config = {"extra": "forbid"}

    skill: str = Field(
        ...,
        min_length=1,
        description="Name of the skill to invoke (e.g., 'pdf-processing', 'code-review')",
    )
    args: Optional[str] = Field(
        None,
        description="Optional arguments to pass to the skill",
    )


def skill_tool_def() -> dict:
    """Return the Skill tool definition for Claude."""
    return {
        "name": "Skill",
        "description": (
            "Invoke a skill to load its full instructions. Skills are modular "
            "capabilities that provide domain-specific guidance, workflows, and "
            "best practices. Use this tool when a task matches one of the available "
            "skills listed in the system prompt. The skill's instructions will be "
            "returned for you to follow. Example: Skill(skill='code-review') to get "
            "code review guidelines."
        ),
        "input_schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "skill": {
                    "type": "string",
                    "description": "Name of the skill to invoke",
                },
                "args": {
                    "type": "string",
                    "description": "Optional arguments to pass to the skill",
                },
            },
            "required": ["skill"],
        },
    }


def skill_impl(params: SkillInput) -> ToolOutput:
    """Execute the Skill tool - load and return skill instructions."""
    skill_name = params.skill
    args = params.args

    # Discover available skills
    skills = discover_skills()

    if skill_name not in skills:
        available = ", ".join(sorted(skills.keys())) if skills else "none"
        return ToolOutput(
            content=f"Skill '{skill_name}' not found. Available skills: {available}",
            success=False,
            metadata={"error_type": "not_found"},
        )

    metadata = skills[skill_name]
    skill_md_path = metadata.path / SKILL_FILENAME

    try:
        skill = load_skill(skill_md_path)
    except (ValueError, OSError) as exc:
        return ToolOutput(
            content=f"Failed to load skill '{skill_name}': {exc}",
            success=False,
            metadata={"error_type": "io_error"},
        )

    # List additional resources in the skill directory
    additional_files = list_skill_files(metadata.path)
    resource_paths = [
        str(f.relative_to(metadata.path))
        for f in additional_files
        if f.name != SKILL_FILENAME
    ]

    # Build the response
    response = {
        "skill": skill.name,
        "description": skill.description,
        "instructions": skill.instructions,
        "skill_path": str(metadata.path),
    }

    if args:
        response["args"] = args

    if resource_paths:
        response["additional_resources"] = resource_paths
        response["resource_note"] = (
            "Additional files are available in the skill directory. "
            "Use read_file to access them if needed."
        )

    return ToolOutput(
        content=json.dumps(response, indent=2),
        success=True,
        metadata={"skill_name": skill_name},
    )


__all__ = ["SkillInput", "skill_impl", "skill_tool_def"]
