# Third-party and excluded material — review inventory

This is a path-based preparation inventory, not a claim that rights clearance is complete. The proposed project MIT/CC BY 4.0 split excludes all material below unless its rights are separately verified and the exact scope is explicitly approved.

| Path or component | Evidence / required treatment |
|---|---|
| `paper/source/icaps/aaai2027.bst` | Its existing header states LaTeX Project Public License version 1 or later and identifies the `merlin.mbs` source. Preserve that header and applicable upstream terms; do not relabel MIT. |
| `paper/source/icaps/aaai2027.sty` | Contains AAAI source restrictions/disclaimers and submission/publication notice options. Preserve the supplied file; review its applicable distribution terms independently. No blanket project license is asserted over it. |
| `paper/` PDFs, ZIP, LaTeX and textual manuscript materials | Historical ICAPS submission; publication/distribution permissions and template terms are separate. Keep original files unchanged. In particular the template's submission notice is not evidence that the paper was accepted or openly licensed. |
| `figures/assets/` and figure assets embedded in the historical paper source | Supplied publication artwork; author ownership and any third-party elements require confirmation. Excluded from blanket software/data licensing until their own scope is approved. |
| New RAS PDFs, manuscript text, figure artwork and journal templates | Not yet published by this documentation branch; review distribution and journal/template terms separately before adding them. |
| `environment/requirements-lock.txt` / `requirements.txt` packages | Dependencies retain their own licenses: NumPy, SciPy, Matplotlib, contourpy, cycler, fonttools, kiwisolver, packaging, Pillow, pyparsing, python-dateutil, six and tzdata. Requirements files are not permission to relicense the installed packages. Inspect the notices for the exact distributed versions before a container archive. |
| `environment/Dockerfile` base image and packages | The Python base image, Debian components, `zstd` and transitive packages retain their upstream terms. If distributing an image, include the applicable notices/source obligations for those components. |
| Bibliographic works and adapted algorithm descriptions | Citations do not grant software or figure rights. `planners/bm_mcts.py` identifies a task adaptation of Gao et al. and says it is not an official implementation; confirm whether any upstream code/assets were copied, and retain any required notices if so. This inventory does not assert that such copying occurred. |
| Any contributor/employer-owned original project code or data | Obtain the relevant rights-holder confirmation. Four paper authors being listed does not establish that those individuals alone can grant all software/data rights. |

The scanned repository contains no bundled font files (`.ttf`, `.otf`, `.woff`, `.woff2`). This does not clear rights for fonts embedded in existing PDFs or supplied images. No original code, data, manuscript, template or artwork was modified to resolve these items.

Before activation, record the approved licensor(s), included paths, explicit exclusions, retained upstream notices and any missing permissions. If a component's rights cannot be confirmed, leave it outside the proposed project grant and decide on its distribution separately.

[MIT template](MIT_CODE_LICENSE_TEMPLATE.txt) · [Data proposal](CC_BY_4_DATA_PROPOSAL.md)
