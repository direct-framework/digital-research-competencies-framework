#!/usr/bin/env python3
"""Validate the DIRECT framework CSV files and build the derived files.

The per-entity CSV files in ``framework/`` are the source of truth. They are
exported from the DIRECT webapp. This script:

1. validates the CSV files (columns, unique slugs, references between
   tables, allowed values, whitespace);
2. writes ``framework/<table>.json`` from each ``framework/<table>.csv``;
3. writes ``framework/DIRECT-framework-all-in-one.json`` and ``.csv``.

Usage::

    python scripts/build_framework.py          # validate and write files
    python scripts/build_framework.py --check  # validate and fail on stale files

Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

FRAMEWORK_DIR = Path(__file__).resolve().parent.parent / "framework"
ALL_IN_ONE = "DIRECT-framework-all-in-one"
LIST_SEPARATOR = "|"

# Expected columns per table, in export order.
COLUMNS = {
    "competency_domain": ["name", "description", "slug", "rank"],
    "competency": ["name", "description", "slug", "competency_domain", "rank"],
    "skill": [
        "name",
        "description",
        "slug",
        "competency",
        "tools_languages_methodologies",
        "learning_resources",
        "related_skills",
        "rank",
    ],
    "skill_level": ["name", "description", "level", "short_description", "focus"],
    "tool_language_methodology": [
        "name",
        "description",
        "slug",
        "kind",
        "url",
        "learning_resources",
    ],
    "learning_resource": ["name", "slug", "language", "url", "provider", "description"],
    "provider": ["name", "slug", "url", "ror", "description"],
}
# Mirrors the non-blank fields of the DIRECT webapp models.
REQUIRED = {
    "competency_domain": ["name", "description", "slug"],
    "competency": ["name", "description", "slug", "competency_domain"],
    "skill": ["name", "description", "slug", "competency"],
    "skill_level": ["name", "description", "level", "short_description"],
    "tool_language_methodology": ["name", "description", "slug", "kind"],
    "learning_resource": ["name", "slug", "language"],
    "provider": ["name", "slug"],
}
# (table, column) -> referenced table. List columns hold slugs joined by "|".
REFERENCES = {
    ("competency", "competency_domain"): "competency_domain",
    ("skill", "competency"): "competency",
    ("skill", "tools_languages_methodologies"): "tool_language_methodology",
    ("skill", "learning_resources"): "learning_resource",
    ("skill", "related_skills"): "skill",
    ("tool_language_methodology", "learning_resources"): "learning_resource",
    ("learning_resource", "provider"): "provider",
}
LIST_COLUMNS = {"tools_languages_methodologies", "learning_resources", "related_skills"}
KINDS = {"tool", "language", "methodology"}

SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
INTEGER_RE = re.compile(r"[0-9]+")
# Django language codes, e.g. "en", "cy", "pt-br", "zh-hans".
LANGUAGE_RE = re.compile(r"[a-z]{2,3}(?:-[a-z0-9]+)*")
URL_RE = re.compile(r"https?://[^\s]+")
ROR_RE = re.compile(r"https://ror\.org/0[a-z0-9]{8}")

Table = list[dict[str, str]]


def read_csv(path: Path) -> tuple[list[str], Table]:
    """Return the header and rows of a UTF-8 CSV file."""
    text = path.read_bytes().decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    return list(reader.fieldnames or []), list(reader)


def load_tables(framework_dir: Path) -> tuple[dict[str, Table], list[str]]:
    """Load all per-entity CSV files and check their columns."""
    tables: dict[str, Table] = {}
    errors: list[str] = []
    for table, expected in COLUMNS.items():
        path = framework_dir / f"{table}.csv"
        if not path.is_file():
            errors.append(f"{path.name}: file is missing")
            tables[table] = []
            continue
        header, rows = read_csv(path)
        if header != expected:
            errors.append(f"{path.name}: columns are {header}, expected {expected}")
        for number, row in enumerate(rows, start=2):
            if None in row or None in row.values():
                errors.append(f"{path.name}:{number}: wrong number of fields")
        tables[table] = rows
    return tables, errors


def split_list(value: str) -> list[str]:
    """Split a list cell such as ``"a|b|c"`` into slugs."""
    return value.split(LIST_SEPARATOR) if value else []


def row_id(table: str, row: dict[str, str]) -> str:
    """Return a readable identifier for error messages."""
    key = "level" if table == "skill_level" else "slug"
    return f"{table}.csv [{row.get(key, '?')}]"


def validate(tables: dict[str, Table]) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for the loaded tables."""
    errors: list[str] = []
    warnings: list[str] = []

    for table, rows in tables.items():
        for row in rows:
            where = row_id(table, row)
            for column, value in row.items():
                if not isinstance(value, str) or not isinstance(column, str):
                    continue
                if value != value.strip():
                    errors.append(
                        f"{where}: '{column}' has leading/trailing whitespace"
                    )
                if column in REQUIRED[table] and not value.strip():
                    errors.append(f"{where}: '{column}' is empty")
            slug = row.get("slug")
            if slug and not SLUG_RE.fullmatch(slug):
                errors.append(f"{where}: slug is not lowercase-kebab-case")
            for column in ("rank", "level"):
                value = row.get(column)
                if value and not INTEGER_RE.fullmatch(value):
                    errors.append(f"{where}: '{column}' is not an integer: {value!r}")
            url = row.get("url")
            if url and not URL_RE.fullmatch(url):
                errors.append(f"{where}: invalid url {url!r}")
            elif url and url.startswith("http://"):
                warnings.append(f"{where}: url uses http://, prefer https:// ({url})")
            elif "url" in row and not url:
                warnings.append(f"{where}: no url")

        # The webapp requires unique slugs, names and skill levels.
        for key in ("level", "slug", "name"):
            counts = Counter(row.get(key) for row in rows if key in row)
            for value, count in counts.items():
                if value and count > 1:
                    errors.append(f"{table}.csv: duplicate {key} {value!r}")

    for row in tables["tool_language_methodology"]:
        if row.get("kind") and row["kind"] not in KINDS:
            errors.append(
                f"{row_id('tool_language_methodology', row)}: kind {row['kind']!r} "
                f"is not one of {sorted(KINDS)}"
            )
    for row in tables["learning_resource"]:
        for language in split_list(row.get("language", "")):
            if not LANGUAGE_RE.fullmatch(language):
                errors.append(
                    f"{row_id('learning_resource', row)}: language {language!r} "
                    "is not an ISO 639 code"
                )
    no_provider = sorted(
        r["slug"] for r in tables["learning_resource"] if not r["provider"]
    )
    if no_provider:
        warnings.append(
            f"learning_resource.csv: {len(no_provider)} entries have no provider: "
            + ", ".join(no_provider)
        )
    for row in tables["provider"]:
        if row.get("ror") and not ROR_RE.fullmatch(row["ror"]):
            errors.append(f"{row_id('provider', row)}: invalid ROR id {row['ror']!r}")

    slugs = {table: {row.get("slug") for row in rows} for table, rows in tables.items()}
    referenced: dict[str, set[str]] = {table: set() for table in tables}
    for (table, column), target in REFERENCES.items():
        for row in tables[table]:
            where = row_id(table, row)
            values = split_list(row.get(column, ""))
            if column not in LIST_COLUMNS and len(values) > 1:
                errors.append(f"{where}: '{column}' must hold a single slug")
            for value, count in Counter(values).items():
                if count > 1:
                    errors.append(f"{where}: '{column}' lists {value!r} twice")
            for value in values:
                referenced[target].add(value)
                if value not in slugs[target]:
                    errors.append(
                        f"{where}: '{column}' references unknown {target} {value!r}"
                    )
                if table == target and value == row.get("slug"):
                    errors.append(f"{where}: '{column}' references itself")

    for table in ("tool_language_methodology", "learning_resource", "provider"):
        unused = sorted(slugs[table] - referenced[table] - {None, ""})
        if unused:
            warnings.append(
                f"{table}.csv: {len(unused)} entries are not referenced: "
                + ", ".join(unused)
            )
    for table in ("tool_language_methodology", "learning_resource"):
        by_url: dict[str, list[str]] = {}
        for row in tables[table]:
            url = row.get("url", "").rstrip("/").casefold()
            if url:
                by_url.setdefault(url, []).append(row.get("slug", "?"))
        for url, entries in by_url.items():
            if len(entries) > 1:
                warnings.append(
                    f"{table}.csv: same url for {', '.join(entries)} ({url})"
                )

    return errors, warnings


def by_rank(rows: Table) -> Table:
    """Sort rows by integer rank, then by name.

    A blank rank sorts as 1000, the default rank of the webapp models.
    """
    return sorted(rows, key=lambda row: (int(row["rank"] or 1000), row["name"]))


def to_json(data: object) -> bytes:
    """Serialise data as indented UTF-8 JSON with a trailing newline."""
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def to_csv(header: list[str], rows: list[list[str]]) -> bytes:
    """Serialise rows as CSV with CRLF row endings, matching the exports."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def build_outputs(tables: dict[str, Table]) -> dict[str, bytes]:
    """Return the derived files as a mapping of file name to content."""
    outputs = {f"{table}.json": to_json(rows) for table, rows in tables.items()}

    domains = []
    csv_rows = []
    for domain in by_rank(tables["competency_domain"]):
        competencies = []
        csv_rows.append([domain["name"], "", "", domain["description"], domain["slug"]])
        for competency in by_rank(
            [
                c
                for c in tables["competency"]
                if c["competency_domain"] == domain["slug"]
            ]
        ):
            skills = by_rank(
                [s for s in tables["skill"] if s["competency"] == competency["slug"]]
            )
            csv_rows.append(
                [
                    "",
                    competency["name"],
                    "",
                    competency["description"],
                    competency["slug"],
                ]
            )
            csv_rows.extend(
                ["", "", s["name"], s["description"], s["slug"]] for s in skills
            )
            competencies.append(
                {
                    "slug": competency["slug"],
                    "name": competency["name"],
                    "description": competency["description"],
                    "skills": [
                        {
                            "slug": s["slug"],
                            "name": s["name"],
                            "description": s["description"],
                        }
                        for s in skills
                    ],
                }
            )
        domains.append(
            {
                "slug": domain["slug"],
                "name": domain["name"],
                "description": domain["description"],
                "competencies": competencies,
            }
        )
    outputs[f"{ALL_IN_ONE}.json"] = to_json({"competency_domains": domains})
    outputs[f"{ALL_IN_ONE}.csv"] = to_csv(
        ["competency_domain", "competency", "skill", "description", "slug"], csv_rows
    )
    return outputs


def normalise(content: bytes) -> bytes:
    """Ignore CRLF/LF differences introduced by git checkouts."""
    return content.replace(b"\r\n", b"\n")


def main(argv: list[str] | None = None) -> int:
    """Validate the CSV files, then write or check the derived files."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="do not write files; exit 1 if derived files are out of date",
    )
    parser.add_argument(
        "--framework-dir",
        type=Path,
        default=FRAMEWORK_DIR,
        help="directory holding the framework CSV files (default: %(default)s)",
    )
    parser.add_argument("--quiet", action="store_true", help="do not print warnings")
    args = parser.parse_args(argv)

    tables, errors = load_tables(args.framework_dir)
    if not errors:
        more_errors, warnings = validate(tables)
        errors.extend(more_errors)
        if not args.quiet:
            for warning in warnings:
                print(f"warning: {warning}", file=sys.stderr)
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    if errors:
        print(f"{len(errors)} validation error(s); no files written.", file=sys.stderr)
        return 1

    stale = []
    for name, content in build_outputs(tables).items():
        path = args.framework_dir / name
        current = path.read_bytes() if path.is_file() else None
        if current is not None and normalise(current) == normalise(content):
            continue
        stale.append(name)
        if not args.check:
            path.write_bytes(content)

    if args.check and stale:
        print(
            "Out of date: " + ", ".join(stale) + "\n"
            "Run `python scripts/build_framework.py` and commit the result.",
            file=sys.stderr,
        )
        return 1
    print(
        "Updated: " + ", ".join(stale) if stale else "All derived files are up to date."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
