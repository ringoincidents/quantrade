# Industrial data Vault export handoff — 2026-11-29 KST
Status: research-only, consumer contract; NOT a deployed or populated Vault. #138 at 35e3ec0059de2f81c50bfd9a6ebedc819109b42c owns source registry/storage. Its private_backup.py verifies normalized RAW_OHLCV CSV and SQLite bars, not macro/industry observations; do not encode economic series as fake OHLCV or add an incompatible production store. Existing Treasury pilot capture time is not original publication. #142 F08 scope unchanged.
 
## Catalog and current availability
| Source | Identity | Evidence already retained | Raw availability |
|---|---|---|---|
| ALFRED | IPG3344S, CAPUTLG3344S | 51 month-end preview run 46142381437 (102 response hashes, derived rows) | raw bytes not retained |
| ALFRED | A34HNO, A34HTI, A34HVS | 3 vintage probe 46203483335 (9 hashes, derived context) | raw bytes not retained |
| WSTS | Sep2026 Monthly Data / 3MMA | 46204478336, pinned SHA256 369cde4bf7a96cebfebed7a061990603aa5d172d2abede08d0f17e8f54258a42 | raw bytes not retained; source copyright/retention review pending |
| ALFRED long common vintage 2026-11-24 | above 5 series, Jan2001–Sep2026 | 46204848604 read timeout, no aggregate correlations | acquisition blocked |
Existing hashes are provenance, not substitutes for raw data. Never mark a source available solely because a derived JSON exists. No new source downloads attempted in this work.
 
## Consumer boundary
industrial_vault_export.py reads an immutable private directory supplied by Vault, does not write a second database or fetch missing data. Exactly six source files plus manifest.json. Manifest SHA256 must be pinned separately. Manifest schema qt-industrial-research-export-v1, purpose REVISED_HISTORY_DESCRIPTIVE_ONLY, rights_attested true, independent_rights_verified false, nonblank review_ref. Entries: id, provider, format, vintage, unit (exactly DEFS), availability_basis REVISED_SNAPSHOT_NOT_PIT, captured_at UTC, sha256, bytes, filename SHA256.csv or SHA256.xlsx. No keys or tokens. Actual operator approval and evidence must exist; parser cannot authenticate rights, capture date or reviewer. The WSTS file is pinned to prior exact hash. ALFRED headers must match 20261124 and date bounds. The parser reconciles workbook values and runs the frozen lead-lag analysis without network; output only aggregate JSON. Source files outside any Git tree, owner-only POSIX permissions, no symlinks, fixed size/ZIP bounds. Trust exclusive filesystem control; no adversarial concurrency, encryption, authentication or remote backup guarantee. Output private directory, exclusive creation.
 
    python research/technical-lab/industrial_vault_export.py /private/export EXPECTED_MANIFEST_SHA256 /private/results/lead-lag.json
 
## Producer work requested from #137/#138
1. Implement a generic macro/industry dataset identity including source ID, geography, frequency, nominal/real, currency/unit, seasonal adjustment, observation period, release/vintage date, capture UTC, availability basis, source hash and rights evidence. Distinguish conservative archived cutoff vs verified publication vs revised-only. Preserve separate versions, no silent overwrite.
2. Establish approved private raw retention and backup/restore of original XLSX/CSV; register previously attempted acquisition and actual gaps, not just successful requests. Use existing approved secret runtime if needed, do not transmit secrets to research. Source-specific rights, access and bounded retrieval diagnostics first; avoid automatic retry after timeout or rate limit. 
3. Export exact six-file bundle and independent manifest hash for this fixed revised-history protocol. Preserve a separate original-release PIT contract for later studies. No fallback to latest revised for PIT, no invented vintage timestamps. Prove restore and offline consumer parity using authorized files before promotion.
 
This is a proposed export interface, not an already implemented producer, mounted private storage, or production integration. Only synthetic end-to-end tests planned in this PR. No paid storage, no scheduler, no main merge, no forecasts/orders. G0 remains BLOCKED.
