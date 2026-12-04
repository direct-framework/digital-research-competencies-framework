"""Tests for scripts/build_framework.py."""

import csv
import json

import build_framework as bf
import pytest

FIXTURE = {
    "competency_domain": [
        {"name": "Domain B", "description": "d", "slug": "domain-b", "rank": "20"},
        {"name": "Domain A", "description": "d", "slug": "domain-a", "rank": "10"},
    ],
    "competency": [
        {
            "name": "Comp A",
            "description": "c",
            "slug": "comp-a",
            "competency_domain": "domain-a",
            "rank": "10",
        },
        {
            "name": "Comp B",
            "description": "c",
            "slug": "comp-b",
            "competency_domain": "domain-b",
            "rank": "10",
        },
    ],
    "skill": [
        {
            "name": "Skill 2",
            "description": "s",
            "slug": "skill-2",
            "competency": "comp-a",
            "tools_languages_methodologies": "python",
            "learning_resources": "",
            "related_skills": "skill-1",
            "rank": "200",
        },
        {
            "name": "Skill 1",
            "description": "s",
            "slug": "skill-1",
            "competency": "comp-a",
            "tools_languages_methodologies": "",
            "learning_resources": "course",
            "related_skills": "skill-2",
            "rank": "100",
        },
    ],
    "skill_level": [
        {
            "name": "None",
            "description": "n",
            "level": "0",
            "short_description": "n",
            "focus": "",
        }
    ],
    "tool_language_methodology": [
        {
            "name": "Python",
            "description": "p",
            "slug": "python",
            "kind": "language",
            "url": "https://www.python.org/",
            "learning_resources": "course",
        }
    ],
    "learning_resource": [
        {
            "name": "Course",
            "slug": "course",
            "language": "en|cy",
            "url": "https://example.org/course",
            "provider": "org",
            "description": "",
        }
    ],
    "provider": [
        {
            "name": "Org",
            "slug": "org",
            "url": "https://example.org/",
            "ror": "https://ror.org/027m9bs27",
            "description": "",
        }
    ],
}


def write_fixture(directory, tables):
    for table, rows in tables.items():
        with open(directory / f"{table}.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=bf.COLUMNS[table], lineterminator="\r\n"
            )
            writer.writeheader()
            writer.writerows(rows)


@pytest.fixture
def framework(tmp_path):
    tables = json.loads(json.dumps(FIXTURE))
    write_fixture(tmp_path, tables)
    return tmp_path, tables


def errors_for(directory):
    tables, errors = bf.load_tables(directory)
    return errors + bf.validate(tables)[0]


def test_valid_fixture_has_no_errors(framework):
    directory, _ = framework
    assert errors_for(directory) == []


@pytest.mark.parametrize(
    ("table", "column", "value", "message"),
    [
        ("skill", "competency", "missing", "references unknown competency"),
        ("skill", "related_skills", "skill-2", "references itself"),
        ("skill", "learning_resources", "course|course", "lists 'course' twice"),
        ("skill", "name", "Skill 2 ", "leading/trailing whitespace"),
        ("skill", "rank", "ten", "not an integer"),
        ("skill", "slug", "Skill_2", "not lowercase-kebab-case"),
        ("tool_language_methodology", "kind", "framework", "is not one of"),
        ("tool_language_methodology", "url", "www.python.org", "invalid url"),
        ("learning_resource", "language", "English", "not an ISO 639 code"),
        ("learning_resource", "provider", "org|other", "single slug"),
        ("provider", "ror", "027m9bs27", "invalid ROR id"),
        ("competency", "description", "", "'description' is empty"),
    ],
)
def test_invalid_values_are_reported(framework, table, column, value, message):
    directory, tables = framework
    tables[table][0][column] = value
    write_fixture(directory, tables)
    assert any(message in error for error in errors_for(directory))


def test_region_language_code_and_blank_optional_fields_are_valid(framework):
    directory, tables = framework
    tables["learning_resource"][0].update(language="pt-br", url="", provider="")
    tables["skill"][0]["rank"] = ""
    write_fixture(directory, tables)
    assert errors_for(directory) == []
    tables_loaded, _ = bf.load_tables(directory)
    assert bf.build_outputs(tables_loaded)


def test_duplicate_name_is_reported(framework):
    directory, tables = framework
    tables["provider"].append({**tables["provider"][0], "slug": "org-2"})
    write_fixture(directory, tables)
    assert any("duplicate name 'Org'" in e for e in errors_for(directory))


def test_duplicate_slug_is_reported(framework):
    directory, tables = framework
    tables["skill"][1]["slug"] = "skill-2"
    write_fixture(directory, tables)
    assert any("duplicate slug 'skill-2'" in e for e in errors_for(directory))


def test_wrong_columns_are_reported(framework):
    directory, _ = framework
    (directory / "provider.csv").write_text(
        "name,slug\r\nOrg,org\r\n", encoding="utf-8"
    )
    assert any("provider.csv: columns are" in e for e in errors_for(directory))


def test_all_in_one_is_ordered_by_rank(framework):
    directory, _ = framework
    tables, _ = bf.load_tables(directory)
    outputs = bf.build_outputs(tables)
    data = json.loads(outputs[f"{bf.ALL_IN_ONE}.json"])
    assert [d["slug"] for d in data["competency_domains"]] == ["domain-a", "domain-b"]
    skills = data["competency_domains"][0]["competencies"][0]["skills"]
    assert [s["slug"] for s in skills] == ["skill-1", "skill-2"]
    rows = outputs[f"{bf.ALL_IN_ONE}.csv"].decode().splitlines()
    assert rows[0] == "competency_domain,competency,skill,description,slug"
    assert [r.rsplit(",", 1)[1] for r in rows[1:]] == [
        "domain-a",
        "comp-a",
        "skill-1",
        "skill-2",
        "domain-b",
        "comp-b",
    ]


def test_check_mode_detects_stale_files_and_write_mode_fixes_them(framework):
    directory, _ = framework
    assert bf.main(["--check", "--quiet", "--framework-dir", str(directory)]) == 1
    assert bf.main(["--quiet", "--framework-dir", str(directory)]) == 0
    assert bf.main(["--check", "--quiet", "--framework-dir", str(directory)]) == 0
    skill_json = json.loads((directory / "skill.json").read_text(encoding="utf-8"))
    assert skill_json[0]["slug"] == "skill-2"


def test_check_ignores_line_ending_differences(framework):
    directory, _ = framework
    bf.main(["--quiet", "--framework-dir", str(directory)])
    path = directory / "skill.json"
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert bf.main(["--check", "--quiet", "--framework-dir", str(directory)]) == 0


def test_invalid_data_blocks_writing(framework):
    directory, tables = framework
    tables["skill"][0]["competency"] = "missing"
    write_fixture(directory, tables)
    assert bf.main(["--quiet", "--framework-dir", str(directory)]) == 1
    assert not (directory / "skill.json").exists()


def test_repository_data_is_valid():
    tables, errors = bf.load_tables(bf.FRAMEWORK_DIR)
    assert errors + bf.validate(tables)[0] == []
