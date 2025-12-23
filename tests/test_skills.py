"""Tests for skill discovery and parsing."""
import pytest

from skills import (
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
    MAX_SKILL_BYTES,
    SKILL_FILENAME,
    SkillMetadata,
    discover_skills,
    format_skills_for_system_prompt,
    list_skill_files,
    load_skill,
    parse_skill_metadata,
)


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


class TestSkillMetadata:
    def test_valid_metadata(self, tmp_path):
        skill_dir = tmp_path / "my-skill"
        skill_dir.mkdir()
        metadata = SkillMetadata(
            name="my-skill",
            description="A test skill",
            path=skill_dir,
        )
        assert metadata.name == "my-skill"
        assert metadata.description == "A test skill"

    def test_name_too_long(self, tmp_path):
        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()
        with pytest.raises(ValueError, match="exceeds"):
            SkillMetadata(
                name="a" * (MAX_NAME_LENGTH + 1),
                description="A test skill",
                path=skill_dir,
            )

    def test_name_invalid_characters(self, tmp_path):
        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()
        with pytest.raises(ValueError, match="lowercase"):
            SkillMetadata(
                name="My_Skill",
                description="A test skill",
                path=skill_dir,
            )

    def test_name_reserved_word(self, tmp_path):
        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()
        with pytest.raises(ValueError, match="reserved"):
            SkillMetadata(
                name="claude-helper",
                description="A test skill",
                path=skill_dir,
            )

    def test_description_too_long(self, tmp_path):
        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()
        with pytest.raises(ValueError, match="exceeds"):
            SkillMetadata(
                name="my-skill",
                description="x" * (MAX_DESCRIPTION_LENGTH + 1),
                path=skill_dir,
            )

    def test_empty_name(self, tmp_path):
        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()
        with pytest.raises(ValueError, match="required"):
            SkillMetadata(
                name="",
                description="A test skill",
                path=skill_dir,
            )

    def test_empty_description(self, tmp_path):
        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()
        with pytest.raises(ValueError, match="required"):
            SkillMetadata(
                name="my-skill",
                description="",
                path=skill_dir,
            )


class TestDiscoverSkills:
    def test_no_skills_directory(self, tmp_path):
        skills = discover_skills(search_paths=[tmp_path / "nonexistent"])
        assert skills == {}

    def test_empty_skills_directory(self, tmp_path):
        skills_dir = tmp_path / ".claude" / "skills"
        skills_dir.mkdir(parents=True)
        skills = discover_skills(search_paths=[skills_dir])
        assert skills == {}

    def test_discover_single_skill(self, tmp_path):
        skills_dir = tmp_path / ".claude" / "skills"
        skill_md = skills_dir / "code-review" / SKILL_FILENAME
        _create_skill_md(
            skill_md,
            name="code-review",
            description="Review code for best practices",
        )

        skills = discover_skills(search_paths=[skills_dir])

        assert len(skills) == 1
        assert "code-review" in skills
        assert skills["code-review"].name == "code-review"
        assert skills["code-review"].description == "Review code for best practices"

    def test_discover_multiple_skills(self, tmp_path):
        skills_dir = tmp_path / ".claude" / "skills"

        _create_skill_md(
            skills_dir / "skill-a" / SKILL_FILENAME,
            name="skill-a",
            description="First skill",
        )
        _create_skill_md(
            skills_dir / "skill-b" / SKILL_FILENAME,
            name="skill-b",
            description="Second skill",
        )

        skills = discover_skills(search_paths=[skills_dir])

        assert len(skills) == 2
        assert "skill-a" in skills
        assert "skill-b" in skills

    def test_project_skills_override_user_skills(self, tmp_path):
        user_skills = tmp_path / "user" / "skills"
        project_skills = tmp_path / "project" / "skills"

        _create_skill_md(
            user_skills / "my-skill" / SKILL_FILENAME,
            name="my-skill",
            description="User version",
        )
        _create_skill_md(
            project_skills / "my-skill" / SKILL_FILENAME,
            name="my-skill",
            description="Project version",
        )

        # Project skills listed first (higher priority)
        skills = discover_skills(search_paths=[project_skills, user_skills])

        assert len(skills) == 1
        assert skills["my-skill"].description == "Project version"

    def test_skip_invalid_skills(self, tmp_path):
        skills_dir = tmp_path / ".claude" / "skills"

        # Valid skill
        _create_skill_md(
            skills_dir / "valid-skill" / SKILL_FILENAME,
            name="valid-skill",
            description="A valid skill",
        )

        # Invalid skill (missing description)
        invalid_dir = skills_dir / "invalid-skill"
        invalid_dir.mkdir(parents=True)
        (invalid_dir / SKILL_FILENAME).write_text(
            "---\nname: invalid-skill\n---\nNo description",
            encoding="utf-8",
        )

        skills = discover_skills(search_paths=[skills_dir])

        assert len(skills) == 1
        assert "valid-skill" in skills
        assert "invalid-skill" not in skills

    def test_skip_hidden_directories(self, tmp_path):
        skills_dir = tmp_path / ".claude" / "skills"

        _create_skill_md(
            skills_dir / ".hidden-skill" / SKILL_FILENAME,
            name="hidden-skill",
            description="Should be skipped",
        )
        _create_skill_md(
            skills_dir / "visible-skill" / SKILL_FILENAME,
            name="visible-skill",
            description="Should be found",
        )

        skills = discover_skills(search_paths=[skills_dir])

        assert len(skills) == 1
        assert "visible-skill" in skills


class TestParseSkillMetadata:
    def test_parse_valid_skill(self, tmp_path):
        skill_md = tmp_path / "skill" / SKILL_FILENAME
        _create_skill_md(
            skill_md,
            name="test-skill",
            description="A test skill for testing",
            instructions="# Instructions\n\nDo the thing.",
        )

        metadata = parse_skill_metadata(skill_md)

        assert metadata.name == "test-skill"
        assert metadata.description == "A test skill for testing"
        assert metadata.path == skill_md.parent

    def test_parse_quoted_values(self, tmp_path):
        skill_md = tmp_path / "skill" / SKILL_FILENAME
        skill_md.parent.mkdir(parents=True)
        skill_md.write_text(
            '''---
name: "quoted-skill"
description: 'Single quoted description'
---
''',
            encoding="utf-8",
        )

        metadata = parse_skill_metadata(skill_md)

        assert metadata.name == "quoted-skill"
        assert metadata.description == "Single quoted description"

    def test_missing_frontmatter(self, tmp_path):
        skill_md = tmp_path / "skill" / SKILL_FILENAME
        skill_md.parent.mkdir(parents=True)
        skill_md.write_text("# Just instructions", encoding="utf-8")

        with pytest.raises(ValueError, match="frontmatter"):
            parse_skill_metadata(skill_md)

    def test_missing_name(self, tmp_path):
        skill_md = tmp_path / "skill" / SKILL_FILENAME
        skill_md.parent.mkdir(parents=True)
        skill_md.write_text(
            "---\ndescription: Has description\n---\n",
            encoding="utf-8",
        )

        with pytest.raises(ValueError, match="name"):
            parse_skill_metadata(skill_md)


class TestLoadSkill:
    def test_load_full_skill(self, tmp_path):
        skill_md = tmp_path / "skill" / SKILL_FILENAME
        _create_skill_md(
            skill_md,
            name="full-skill",
            description="A complete skill",
            instructions="# Getting Started\n\nFollow these steps.",
        )

        skill = load_skill(skill_md)

        assert skill.name == "full-skill"
        assert skill.description == "A complete skill"
        assert "Getting Started" in skill.instructions
        assert skill.path == skill_md.parent

    def test_load_skill_strips_instructions(self, tmp_path):
        skill_md = tmp_path / "skill" / SKILL_FILENAME
        skill_md.parent.mkdir(parents=True)
        skill_md.write_text(
            """---
name: test-skill
description: Test
---


  # Instructions

Content here.

""",
            encoding="utf-8",
        )

        skill = load_skill(skill_md)

        assert skill.instructions.startswith("# Instructions")
        assert skill.instructions.endswith("Content here.")


class TestFormatSkillsForSystemPrompt:
    def test_empty_skills(self):
        result = format_skills_for_system_prompt({})
        assert result == ""

    def test_format_single_skill(self, tmp_path):
        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()
        skills = {
            "my-skill": SkillMetadata(
                name="my-skill",
                description="Does something useful",
                path=skill_dir,
            ),
        }

        result = format_skills_for_system_prompt(skills)

        assert "<available_skills>" in result
        assert "my-skill" in result
        assert "Does something useful" in result
        assert "</available_skills>" in result

    def test_format_multiple_skills_sorted(self, tmp_path):
        skill_dir = tmp_path / "skill"
        skill_dir.mkdir()
        skills = {
            "zebra-skill": SkillMetadata(
                name="zebra-skill",
                description="Last alphabetically",
                path=skill_dir,
            ),
            "alpha-skill": SkillMetadata(
                name="alpha-skill",
                description="First alphabetically",
                path=skill_dir,
            ),
        }

        result = format_skills_for_system_prompt(skills)

        alpha_pos = result.find("alpha-skill")
        zebra_pos = result.find("zebra-skill")
        assert alpha_pos < zebra_pos, "Skills should be sorted alphabetically"


class TestListSkillFiles:
    def test_list_files_in_skill(self, tmp_path):
        skill_dir = tmp_path / "my-skill"
        skill_dir.mkdir()
        (skill_dir / SKILL_FILENAME).write_text("content", encoding="utf-8")
        (skill_dir / "REFERENCE.md").write_text("ref", encoding="utf-8")

        scripts_dir = skill_dir / "scripts"
        scripts_dir.mkdir()
        (scripts_dir / "helper.py").write_text("# script", encoding="utf-8")

        files = list_skill_files(skill_dir)

        file_names = [f.name for f in files]
        assert "SKILL.md" in file_names
        assert "REFERENCE.md" in file_names
        assert "helper.py" in file_names

    def test_list_files_skips_hidden(self, tmp_path):
        skill_dir = tmp_path / "my-skill"
        skill_dir.mkdir()
        (skill_dir / SKILL_FILENAME).write_text("content", encoding="utf-8")
        (skill_dir / ".hidden").write_text("hidden", encoding="utf-8")

        files = list_skill_files(skill_dir)

        file_names = [f.name for f in files]
        assert "SKILL.md" in file_names
        assert ".hidden" not in file_names

    def test_list_files_nonexistent_dir(self, tmp_path):
        files = list_skill_files(tmp_path / "nonexistent")
        assert files == []
