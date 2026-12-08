# Archive of the editorial artifacts

Live writes to Omeka produce local artifacts: before-edit copies, item-set snapshots, edit lists, run logs, and Data Story downloads. These artifacts can contain non-public metadata. Git does not track them in this repository.

## Two copies

| Copy           | Location                            | Content                                                                  |
| -------------- | ----------------------------------- | ------------------------------------------------------------------------ |
| Working copy   | Local archive repository            | Small artifacts at their source paths, `inventory.csv`, and `SHA256SUMS` |
| Long-term copy | Zenodo record with restricted files | The archive repository at a commit, plus the downloaded media copies     |

- Concept DOI: [10.5281/zenodo.24838133](https://doi.org/10.5281/zenodo.24838133)
- Version 2026.12.04: [10.5281/zenodo.24838134](https://doi.org/10.5281/zenodo.24838134)

Zenodo shows the title and description of the record to all users. Only the project team can download the files. The title and description are neutral. They do not name records, rights findings, or third-party content.

## Content of a version

- `sgb-artifacts-<version>-partNN.zip`: zip parts of at most 2 GB. Each part opens alone.
- `inventory.csv`: the path, zip part, size, and SHA-256 hash of each file. A file with a value in `same_content_as` has the same content as that path. The part holds it only once.
- `README.txt`: the version, and the commit and tree of the archive repository.
- `SHA256SUMS`: the hashes of the files above.

The inventory of the archive repository marks media copies with a `zenodo:` archive path. Git does not hold them, because many are larger than the GitHub limit.

## Before you publish a version

Do this after a batch of live writes. Do it again before the Omeka collection retires. The `tools/` folder and its README in the local archive repository hold the steps.

- Compare the inventory and the zip members in both directions. Count each `same_content_as` entry.
- Check that each `same_content_as` entry has the hash of the member it names.
- Run `shasum -a 256 -c SHA256SUMS` on the packaged files before the upload.
- Restore the earlier media copies from the previous Zenodo version. Check their hashes.
- Get approval from the project lead. Then publish the version.
- Write the version DOI in this file and in the [change history](transformations/README.md).

Remove local artifacts only after both copies pass the checks. Ask the project lead first.

## Rules

- Never add credentials, such as `.env`.
- Keep the location of the local archive repository out of this repository.
- Keep the files restricted. A published Zenodo record is permanent.
