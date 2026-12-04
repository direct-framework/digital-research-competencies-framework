# Contributing to the framework data

This file describes how changes to the DIRECT framework data are proposed, reviewed and applied.
The [DIRECT contributing guidelines](https://github.com/direct-framework/.github/blob/main/CONTRIBUTING.md)
cover the contributor agreement, the code of conduct and other ways to contribute.

## Where the data lives

The database of the [DIRECT webapp](https://github.com/direct-framework/direct-webapp) holds the framework data.
The CSV files in [`framework/`](framework/) are exports from that database.
[`scripts/build_framework.py`](scripts/build_framework.py) validates the CSV files.
It also derives the JSON files and the `DIRECT-framework-all-in-one` files from them.
A change made only to the files in this repository is overwritten by the next export from the webapp.
[`framework/README.md`](framework/README.md) describes the tables and their fields.

## Propose a change

Open an [issue](https://github.com/direct-framework/digital-research-competencies-framework/issues) for each proposal.
Search the open and closed issues first, because many skills and resources have been proposed before.
Use one issue per skill, tool or learning resource, so that each proposal can be discussed and closed separately.
Include the following information.

| Proposal | Information | Label |
| --- | --- | --- |
| New learning resource | name, URL, provider, language, and the skills or tools it teaches | `training & learning` |
| New tool, language or methodology | name, kind, URL, a one-sentence description, and the skills it belongs to | `Tools languages and methodologies` |
| New skill | name, a one-sentence description, the competency, related skills, and the roles that need it | `skills & competencies` |
| Change to a skill or competency | slug, current text, proposed text, and the reason for the change | `skills & competencies` |
| Error in the data, such as a broken link | file, slug, field, current value and correct value | `bug` |

Maintainers add the label if you cannot.
Issue templates for these proposals are planned in
[issue 319](https://github.com/direct-framework/digital-research-competencies-framework/issues/319).

If you use Git, you can also open a pull request that edits the CSV files.
The pull request then states the exact proposed change.
A maintainer applies it in the webapp as described below.

## Review

The Framework Working Group maintains the framework.
It discusses proposals in the issue and at its meetings every two weeks.
The [DIRECT governance document](https://github.com/direct-framework/.github/blob/main/GOVERNANCE.md)
lists the members, meetings and contact channels.

## Apply an accepted change

Maintainers with access to the webapp admin apply accepted changes.

1. Make the change in the webapp admin.
   To add or change many rows, import a CSV file through the admin.
   Import tables in this order, because later tables reference earlier ones:
   competency domains, competencies, providers, learning resources, skill levels,
   tools, languages and methodologies, skills.
2. Export all tables from the webapp admin as CSV and replace the files in `framework/`.
3. Run `python scripts/build_framework.py`.
   The script validates the CSV files and regenerates the JSON and all-in-one files.
   If the export is invalid, the script lists the errors and writes nothing.
4. Commit the changed files on a branch and open a pull request.
   Reference the issue in the description, for example `Closes #275`.
   The `Validate framework data` workflow runs the same checks on the pull request.

## Data conventions

- Names are unique within each table.
- Slugs are lowercase words joined by hyphens, for example `metadata-standards`.
- Keep the slug when you rename an entry.
  The CSV files reference entries by slug, so a new slug requires updating every reference.
- The columns `tools_languages_methodologies`, `learning_resources`, `related_skills` and `language`
  separate multiple values with `|`.
- `related_skills` is symmetric: if skill A lists skill B, skill B also lists skill A.
- `kind` is `tool`, `language` or `methodology`.
- `language` holds language codes, for example `en` or `en|cy`.
- `ror` holds the [ROR](https://ror.org/) identifier of a provider, if it has one.
- URLs use `https` where the site supports it.
