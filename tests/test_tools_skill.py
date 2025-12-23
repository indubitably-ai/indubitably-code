"""Tests for the Skill tool."""
import json

import pytest

from skills import SKILL_FILENAME
from tools_skill import SkillInput, skill_impl, skill_tool_def


def _create_skill_md(path, name, description, instructions=""):
    """Helper to create a SKILL.md file."""
    content = f"""---
name: {name}
description: {description}
---

{instructions}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class TestSkillToolDef:
    def test_tool_definition_structure(self):
        defn = skill_tool_def()

        assert defn["name"] == "Skill"
        assert "invoke" in defn["description"].lower()
        assert defn["input_schema"]["type"] == "object"
        assert "skill" in defn["input_schema"]["properties"]
        assert "skill" in defn["input_schema"]["required"]

    def test_optional_args_parameter(self):
        defn = skill_tool_def()

        assert "args" in defn["input_schema"]["properties"]
        assert "args" not in defn["input_schema"]["required"]


class TestSkillInput:
    def test_valid_input(self):
        inp = SkillInput(skill="my-skill")
        assert inp.skill == "my-skill"
        assert inp.args is None

    def test_input_with_args(self):
        inp = SkillInput(skill="my-skill", args="--verbose")
        assert inp.skill == "my-skill"
        assert inp.args == "--verbose"

    def test_empty_skill_rejected(self):
        with pytest.raises(ValueError):
            SkillInput(skill="")


class TestSkillImpl:
    def test_skill_not_found(self, tmp_path, monkeypatch):
        # Ensure no skills are found
        monkeypatch.setattr(
            "tools_skill.discover_skills",
            lambda: {},
        )

        params = SkillInput(skill="nonexistent")
        result = skill_impl(params)

        assert not result.success
        assert "not found" in result.content.lower()
        assert result.metadata.get("error_type") == "not_found"

    def test_skill_found_and_loaded(self, tmp_path, monkeypatch):
        skills_dir = tmp_path / ".claude" / "skills"
        skill_md = skills_dir / "test-skill" / SKILL_FILENAME
        _create_skill_md(
            skill_md,
            name="test-skill",
            description="A test skill for testing",
            instructions="# Instructions\n\nDo the testing thing.",
        )

        # Mock discover_skills to use our temp directory
        from skills import SkillMetadata

        monkeypatch.setattr(
            "tools_skill.discover_skills",
            lambda: {
                "test-skill": SkillMetadata(
                    name="test-skill",
                    description="A test skill for testing",
                    path=skill_md.parent,
                )
            },
        )

        params = SkillInput(skill="test-skill")
        result = skill_impl(params)

        assert result.success
        data = json.loads(result.content)
        assert data["skill"] == "test-skill"
        assert data["description"] == "A test skill for testing"
        assert "Instructions" in data["instructions"]
        assert result.metadata.get("skill_name") == "test-skill"

    def test_skill_with_args(self, tmp_path, monkeypatch):
        skills_dir = tmp_path / ".claude" / "skills"
        skill_md = skills_dir / "my-skill" / SKILL_FILENAME
        _create_skill_md(
            skill_md,
            name="my-skill",
            description="Test skill",
            instructions="# Test",
        )

        from skills import SkillMetadata

        monkeypatch.setattr(
            "tools_skill.discover_skills",
            lambda: {
                "my-skill": SkillMetadata(
                    name="my-skill",
                    description="Test skill",
                    path=skill_md.parent,
                )
            },
        )

        params = SkillInput(skill="my-skill", args="--flag value")
        result = skill_impl(params)

        assert result.success
        data = json.loads(result.content)
        assert data["args"] == "--flag value"

    def test_skill_with_additional_resources(self, tmp_path, monkeypatch):
        skills_dir = tmp_path / ".claude" / "skills"
        skill_dir = skills_dir / "resource-skill"
        skill_md = skill_dir / SKILL_FILENAME
        _create_skill_md(
            skill_md,
            name="resource-skill",
            description="Skill with resources",
            instructions="See REFERENCE.md for details",
        )

        # Add additional resource files
        (skill_dir / "REFERENCE.md").write_text("# Reference", encoding="utf-8")
        scripts_dir = skill_dir / "scripts"
        scripts_dir.mkdir()
        (scripts_dir / "helper.py").write_text("# Helper", encoding="utf-8")

        from skills import SkillMetadata

        monkeypatch.setattr(
            "tools_skill.discover_skills",
            lambda: {
                "resource-skill": SkillMetadata(
                    name="resource-skill",
                    description="Skill with resources",
                    path=skill_dir,
                )
            },
        )

        params = SkillInput(skill="resource-skill")
        result = skill_impl(params)

        assert result.success
        data = json.loads(result.content)
        assert "additional_resources" in data
        assert "REFERENCE.md" in data["additional_resources"]
        assert "scripts/helper.py" in data["additional_resources"]
        assert "resource_note" in data

    def test_lists_available_skills_on_not_found(self, tmp_path, monkeypatch):
        from skills import SkillMetadata

        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()

        monkeypatch.setattr(
            "tools_skill.discover_skills",
            lambda: {
                "skill-a": SkillMetadata(
                    name="skill-a",
                    description="First",
                    path=skill_dir,
                ),
                "skill-b": SkillMetadata(
                    name="skill-b",
                    description="Second",
                    path=skill_dir,
                ),
            },
        )

        params = SkillInput(skill="nonexistent")
        result = skill_impl(params)

        assert not result.success
        assert "skill-a" in result.content
        assert "skill-b" in result.content
