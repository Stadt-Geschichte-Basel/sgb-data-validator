# SGB Data Validator

[![Code license](https://img.shields.io/github/license/Stadt-Geschichte-Basel/sgb-data-validator.svg)](LICENSE-AGPL.md)
[![GitHub issues](https://img.shields.io/github/issues/Stadt-Geschichte-Basel/sgb-data-validator.svg)](https://github.com/Stadt-Geschichte-Basel/sgb-data-validator/issues)
[![DOI](https://zenodo.org/badge/1067376900.svg)](https://doi.org/10.5281/zenodo.25120322)
[![Software Heritage](https://archive.softwareheritage.org/badge/origin/https://github.com/Stadt-Geschichte-Basel/sgb-data-validator/)](https://archive.softwareheritage.org/browse/origin/?origin_url=https://github.com/Stadt-Geschichte-Basel/sgb-data-validator)

## Archive and reuse

SGB Data Validator checks Omeka S metadata for Stadt.Geschichte.Basel and helps to edit and recover records.

The project closed on 31 December 2026. This repository is a read-only archive. After that date there is no maintenance or support.

- The final release is v1.0.0. Its Concept DOI is [10.5281/zenodo.25120322](https://doi.org/10.5281/zenodo.25120322). Later documentation commits on `main` do not change the release.
- Get the software from the GitHub release or the Zenodo DOI. You can fork it under the licenses below.
- Cite the software with [CITATION.cff](CITATION.cff).
- Install and usage instructions are in [Get started](#get-started) below.
- The software needs Python, `uv`, and an Omeka S instance with its API. Other dependencies are in `pyproject.toml` and `uv.lock`. Test it with your own Omeka version before you rely on it.
- This repository does not contain the protected working files. They are a separate restricted Zenodo deposit (Concept DOI [10.5281/zenodo.24838133](https://doi.org/10.5281/zenodo.24838133)). See the [editorial archive guide](docs/archive.md).
- Accessibility: see the [accessibility statement](https://github.com/Stadt-Geschichte-Basel/.github/blob/main/ACCESSIBILITY.md).
- Contact: info@stadtgeschichtebasel.ch. The address is expected to work until the end of 2031. A response is not guaranteed.

Stadt.Geschichte.Basel (SGB) researches and documents Basel’s history. The team uses Omeka S to catalog book illustrations and reusable sources from the Data Stories. The public research data platform gives readers access to the sources behind the publications. [Project documentation](https://dokumentation.stadtgeschichtebasel.ch/) · [Research data platform](https://forschung.stadtgeschichtebasel.ch/)

An Omeka item describes a source. Its media records describe the attached files, with fields for format, rights, and license. The validator checks required fields, duplicate identifiers, and allowed values such as historical periods. Its reports link to the records that need review. [SGB data model](https://dokumentation.stadtgeschichtebasel.ch/products/research-data/datamodel/)

## Get started

Install `uv`. [Installation guide](https://docs.astral.sh/uv/getting-started/installation/)

```sh
git clone https://github.com/Stadt-Geschichte-Basel/sgb-data-validator.git
cd sgb-data-validator
uv sync --locked
cp example.env .env
```

Open `.env` in a text editor.

- Set `OMEKA_URL` to the address of your Omeka instance, such as `https://omeka.unibe.ch`.
- Set `ITEM_SET_ID` to the number in your item set’s admin URL.
- For private records or edits, enter your Omeka key in `KEY_IDENTITY` and `KEY_CREDENTIAL`. For public checks, leave both values empty and pass `--public-only`. [Omeka API key guide](https://omeka.org/s/docs/user-manual/admin/users/#api-keys)
- Omeka requests ignore `HTTP_PROXY` and `HTTPS_PROXY`. The validator needs a direct connection to Omeka.

## Check an item set

```sh
uv run --locked sgb validate --export-csv
```

The command prints a report and saves CSV files in `validation_reports/`. Open `items_validation.csv` or `media_validation.csv`. Use the `edit_link` column to find a record in Omeka. Use `--max-file-size MB` to change the file size warning limit.

The command compares the records that it fetched with the totals that Omeka reports for the item set and for its media. If a count differs, the command prints both numbers to stderr and exits with code 1. It writes no report. `sgb download` saves the expected totals in `download_metadata.json`. `sgb validate DIR` compares them with the snapshot files. If a snapshot has no saved totals, the command prints a warning and continues.

## Preview edits

```sh
uv run --locked sgb download
uv run --locked sgb transform RAW_DIR
uv run --locked sgb validate EDITED_DIR
uv run --locked sgb update RAW_DIR EDITED_DIR
```

Replace `RAW_DIR` with the directory that `download` prints. Replace `EDITED_DIR` with the directory that `transform` prints. The transform keeps the original JSON and writes a cleaned copy. For manual edits, change the JSON in the copy. Keep each record’s `o:id`.

**Warning:** The commands with `--apply` change data in a live Omeka instance. The project's Omeka instance is not maintained. To reuse them, you need your own instance and credentials.

Review the update preview. Pause other Omeka writers during a maintenance window. Run the update again with `--apply --exclusive-write`. The command skips recent edits and saves private copies before it changes records.

## Add records or recover an item set

- Use `uv run --locked sgb create item item.json` to preview a new item. See the [JSON examples](examples/omeka-json.md) to attach a media file.
- Use `uv run --locked sgb backup` to save metadata and original files. Use `uv run --locked sgb restore BACKUP_DIR` to preview recovery. Replace `BACKUP_DIR` with the path that `backup` prints. Follow the [recovery guide](docs/recovery.md) before you restore.

Run `uv run --locked sgb --help` to see all commands.

[Published reports](https://dokumentation.stadtgeschichtebasel.ch/sgb-data-validator/validation-reports.html) · [Transformation history](docs/transformations/README.md) · [Changelog](CHANGELOG.md) · [Recovery guide](docs/recovery.md) · [Tests](test/README.md) · [Contributing](CONTRIBUTING.md) · [Citation](CITATION.cff)

Code uses the [AGPL-3.0-only license](LICENSE-AGPL.md). Project data uses the [CC BY 4.0 license](LICENSE-CCBY.md) where indicated. Access to the editorial archive is restricted. [Editorial archive guide](docs/archive.md)

The Euclid Circular B web fonts in the documentation theme use a separate license. [Swiss Typefaces](https://www.swisstypefaces.com/support/license/) · [SGB Theme archive](https://github.com/Stadt-Geschichte-Basel/sgb-theme/issues/16)
