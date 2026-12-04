# Scripts

## Build and validate the framework files

The per-entity CSV files in [`framework/`](../framework) are the source of truth.
[`build_framework.py`](build_framework.py) validates them and writes the derived files:

- `framework/<table>.json` from each `framework/<table>.csv`;
- `framework/DIRECT-framework-all-in-one.json` and `framework/DIRECT-framework-all-in-one.csv`
  (domains, competencies and skills ordered by `rank`).

The script needs Python 3.10 or newer and no other packages.

```shell
python scripts/build_framework.py          # validate the CSV files and write the derived files
python scripts/build_framework.py --check  # validate and fail if derived files are out of date
```

Validation errors stop the build.
They cover missing or renamed columns, empty required fields, leading or trailing whitespace,
duplicate slugs, references to unknown slugs (including `|`-separated list columns),
self-references in `related_skills`, invalid `kind`, `language`, `rank`, `url` and `ror` values.
Warnings list entries that are not referenced, learning resources without a provider,
duplicate URLs and `http://` URLs.

The [validate framework data](../.github/workflows/validate-framework.yml) workflow runs
`--check` and the tests on every pull request.

Run the tests with:

```shell
python -m pytest scripts/tests/test_build_framework.py
```
