# Release, rights and stable archive

This is the publication preparation plan. No license is granted by this document, and no new release, DOI or public manuscript is asserted.

## Preserve the scientific release

The original scientific artifact is **v1.0**, commit `fe2d5d2a6d3f9b39b54570c69fe1b0cd2eee434c`. Keep its Git tag, source/configuration mappings, complete recorded outcomes, raw-record index and historical ICAPS manuscript intact. Later RAS prose, figures and supplemental topology evidence are separate publication materials. Documentation updates can be published after author approval without replacing the scientific identity.

The anonymous v1.0 snapshot was accessible without authentication on 2026-12-30; it lists expiry on 2027-04-19. The known GitHub remote returned HTTP 404 to an unauthenticated check on 2026-12-30, so it is not currently verified as a public access route.

## Proposed rights split — approval required

| Material | Proposed treatment |
|---|---|
| Original project software and reproduction scripts | MIT, subject to all rights holders' approval |
| Original generated experimental data, tables and protocol descriptions | CC BY 4.0, subject to all rights holders' approval |
| Third-party software, templates, supplied assets and adapted material | Retain the applicable upstream terms and attribution; exclude from any blanket project license |
| Manuscript text, submitted PDFs, publisher material and publication artwork | Approve their distribution separately; do not assume that the proposed software/data licenses apply |

Before applying the split, inventory third-party material and confirm the applicable contributor/employer permissions. Record which paths each approved license covers, retain notices and add exclusions. The current branch deliberately supplies neither an effective top-level LICENSE nor a license assertion in `CITATION.cff`.

Reviewable non-effective files: [licensing proposals](licensing-proposals/README.md), [full MIT template](licensing-proposals/MIT_CODE_LICENSE_TEMPLATE.txt), [CC BY 4.0 data scope](licensing-proposals/CC_BY_4_DATA_PROPOSAL.md), and [third-party exclusions](licensing-proposals/THIRD_PARTY_AND_EXCLUSIONS.md).

## Proposed deposits — approval required

1. **Scientific artifact:** archive the original v1.0 code/configuration/evidence identity with `MANIFEST.json`, `VERSION`, provenance, dependencies, reproduction commands, complete outcome tables and raw records. Supply SHA-256 checksums for the downloadable files. Any accompanying new navigation must explicitly identify itself as later documentation.
2. **RAS supplement evidence:** archive the independent topology protocol, all 18 inputs, all method conditions and repetitions, complete results, analysis and source bindings separately. Keep adverse, null and favorable results together. Link the dataset to the RAS supplement without merging it into E0/E1.
3. **Manuscript materials:** publish the author-approved RAS PDF/source and figure-to-data map only after approval. Preserve the historical ICAPS files as history, not as the current RAS paper.

Zenodo is a suitable proposed archive, subject to the authors choosing it. Its current default record limit is 100 files and 50 GB; the 32-part approximately 1.57 GB compressed original raw stream is within that limit. Pack the many small source/table files into a small number of logical archives, retaining the original paths and checksums. A GitHub-integrated Zenodo deposit requires a public repository and archives subsequent GitHub releases; a direct deposit is an alternative when publishing a selected snapshot. No account authorization, draft creation or upload has been performed.

A reserved DOI belongs to a draft and is not proof of a public deposit. Add a DOI to `CITATION.cff`, README, manuscript Data Availability and the dataset's related identifiers only after the intended record is created and its publication status is verified. Use each version's DOI for an exact snapshot; do not invent a DOI or reuse the journal article DOI for a data deposit.

## Verify after approved publication

- Record the approved repository visibility, published commit, unchanged v1.0 tag, actual archive identifiers and license scope.
- From a request/session with no Cookie or Authorization header, open the landing pages and download `VERSION`, `MANIFEST.json`, provenance, key planner/configuration files and the data index; compare SHA-256 to the approved local files.
- Verify complete downloadable archives by size and checksum, then extract selected cases and execute the documented matrix/statistics checks in an isolated copy. Do not replace original measured timings with fresh checks.
- Check all manuscript/repository/archive links in both directions. Preserve the anonymous snapshot as a historical route until a stable replacement has been verified.

Official guidance checked 2026-12-30: [GitHub citation files](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-citation-files), [GitHub/Zenodo archiving](https://docs.github.com/en/repositories/archiving-a-github-repository/referencing-and-citing-content), [Zenodo files and limits](https://help.zenodo.org/docs/deposit/manage-files/), [Zenodo DOI reservation](https://help.zenodo.org/docs/deposit/describe-records/reserve-doi/).
