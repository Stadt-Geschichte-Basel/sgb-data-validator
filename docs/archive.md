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

## Procedure for a new version

Do these steps after a batch of live writes. Do them again before the Omeka collection retires.

1. Copy the new artifacts into the local archive repository. Use the scripts that made the last version.
2. Append the inventory and update the checksums.
3. Run `shasum -a 256 -c SHA256SUMS` in the archive repository.
4. Commit the changes in the archive repository.
5. Download the earlier media copies from the previous Zenodo version with the access token. Local cleanup removed them. Check the downloaded zip parts with the earlier `SHA256SUMS`. Extract the media copies. Check each one against the hash in the earlier inventory.
6. Make the zip parts from the commit of step 4, the earlier media copies, and the new media copies.
7. Write the inventory, `README.txt`, and a new `SHA256SUMS` for the zip parts, the inventory, and `README.txt`. Do not upload the `SHA256SUMS` of the archive repository.
8. Run `shasum -a 256 -c SHA256SUMS` on the packaged files. Do this before the upload.
9. Hash each zip member and compare it with the inventory.
10. Check that each inventory entry is in a zip part, or has a `same_content_as` entry that is. Check that each file in the archive repository and each media copy has an inventory entry.
11. For each `same_content_as` entry, compare the hash of the alias with the hash of the referenced zip member. Take the alias hash from its source file. If cleanup removed that file, take it from the earlier inventory. Accept the entry only if they match.
12. Open a new version of the Zenodo record.
13. Remove the files that the new version inherits from the old version.
14. Upload the new files.
15. Compare the MD5 hashes from the Zenodo API with the local files.
16. Get approval from the project lead. Then publish the version.
17. Download the files with the access token. Run `shasum -a 256 -c SHA256SUMS`.
18. Write the version DOI in this file and in the [change history](transformations/README.md).

Remove local artifacts only after both copies pass the checks. Ask the project lead first.

## Rules

- Never add credentials, such as `.env`.
- Keep the location of the local archive repository out of this repository.
- Keep the files restricted. A published Zenodo record is permanent.
