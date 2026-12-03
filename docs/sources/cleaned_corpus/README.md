# Corpus cleaning report

Cleaned copies of the ten requested SU Handicaptillæg Markdown documents. The FAQ was processed first. Synced source files were not modified.

Removed cookie banners, search/pagination footers, broken video-player scaffolding, isolated UI labels, and empty-alt image tags. Preserved source URL/title metadata, all headings, FAQ answer branches, tables, links, and instructional images with descriptive captions. No legal wording or link targets were rewritten.

The adjacent cleaning_manifest.json records hashes, original line locations, and the full text of each removed block. Video transcripts were not present in the sources and have not been reconstructed. Cross-links and potentially broken content links remain available for later review.

| Document | Raw words | Cleaned words | Removed blocks |
| --- | ---: | ---: | ---: |
| [www.su.dk_handicaptillaeg_spoergsmaal-og-svar-om-handicaptillaeg.md](www.su.dk_handicaptillaeg_spoergsmaal-og-svar-om-handicaptillaeg.md) | 3395 | 3313 | 8 |
| [www.su.dk_handicaptillaeg_betingelser-for-handicaptillaeg.md](www.su.dk_handicaptillaeg_betingelser-for-handicaptillaeg.md) | 757 | 576 | 5 |
| [www.su.dk_handicaptillaeg_dit-fribeloeb-er-nedsat-naar-du-modtager-handicaptillaeg.md](www.su.dk_handicaptillaeg_dit-fribeloeb-er-nedsat-naar-du-modtager-handicaptillaeg.md) | 395 | 331 | 2 |
| [www.su.dk_handicaptillaeg_klage-handicaptillaeg.md](www.su.dk_handicaptillaeg_klage-handicaptillaeg.md) | 1392 | 1322 | 4 |
| [www.su.dk_handicaptillaeg_om-dokumentation.md](www.su.dk_handicaptillaeg_om-dokumentation.md) | 2612 | 2542 | 4 |
| [www.su.dk_handicaptillaeg_om-dokumentation_eksempler-paa-dokumentation-paa-udvalgte-funktionsnedsaetteler.md](www.su.dk_handicaptillaeg_om-dokumentation_eksempler-paa-dokumentation-paa-udvalgte-funktionsnedsaetteler.md) | 1237 | 1170 | 3 |
| [www.su.dk_handicaptillaeg_saadan-soeger-du-handicaptillaeg.md](www.su.dk_handicaptillaeg_saadan-soeger-du-handicaptillaeg.md) | 1165 | 1098 | 3 |
| [www.su.dk_handicaptillaeg_saadan-vurderer-vi-ansoegninger-om-handicaptillaeg.md](www.su.dk_handicaptillaeg_saadan-vurderer-vi-ansoegninger-om-handicaptillaeg.md) | 1531 | 1234 | 5 |
| [www.su.dk_handicaptillaeg_status-paa-behandling-af-sager-handicaptillaeg.md](www.su.dk_handicaptillaeg_status-paa-behandling-af-sager-handicaptillaeg.md) | 1220 | 1156 | 2 |
| [www.su.dk_handicaptillaeg_udbetaling-af-handicaptillaeg.md](www.su.dk_handicaptillaeg_udbetaling-af-handicaptillaeg.md) | 419 | 355 | 2 |

Total: 14,123 → 13,097 whitespace-delimited words (includes Markdown; not a token count).

Verification passed: all 31 FAQ questions retained; all Markdown headings and table rows preserved; every word and numerical value outside the recorded artifact removals preserved; no targeted artifacts remain; cleaning is idempotent; original source bytes unchanged.
