# QT 1.0 verification deployment and owner runbook — 2026-11-29
Status: preparatory, not authorization. PR #173 draft, tested executable c530f9093bd7144a4700d5ab5f538c5df06bc7b1. Preserve existing #142 F08, #150 operations and #174 inactive IPS. No real account read/order, main merge, paid service or production mutation.

## 1. Founder: read-only VPS inventory
Run on existing Vultr terminal as authorized operator. No secrets, holdings, env values, config files or job payloads. Permission failure is a result, not permission escalation. Do not paste unrelated terminal history. Commands do not install, restart or modify services.
```sh
printf '\n--- resources ---\n'
nproc; free -m; df -h / /opt /var/lib
printf '\n--- checkout ---\n'
git -C /opt/quantrade rev-parse HEAD 2>/dev/null || echo CHECKOUT_UNAVAILABLE
printf '\n--- units ---\n'
for u in qt-public-duty.timer qt-operations-audit.timer qt-audit-hq-prepare.timer squid.service qt-public-duty.service qt-operations-audit.service qt-audit-hq-prepare.service; do
  printf '%s\n' "$u"
  systemctl show "$u" -p LoadState -p ActiveState -p SubState -p UnitFileState -p Result --no-pager
done
printf '\n--- database metadata ---\n'
for p in /var/lib/qt-public-duty/public.sqlite /var/lib/qt-operations-audit/audit.sqlite /var/lib/qt-audit-hq/outbox.sqlite; do
  stat -c '%a %U %s bytes %n' "$p" 2>/dev/null || echo DB_METADATA_UNAVAILABLE
done
```
Return only above output privately. Do not use chmod or install packages to obtain it. If disk/DB access is unavailable, retain BLOCKED. Audit private backups, encryption at rest, storage ownership and capacity with approved operator before deployment. No existing Railway volume observed; do not create one or assume ephemeral filesystem persists.

## 2. Data source disposition
Existing #138 provider matrix, #142 actual schema probes and #171 source/valuation research remain authoritative evidence; earlier KRX "no key" is superseded only by fixed 11/25 schema probes. This table is an admission matrix, not blanket licenses or activation.
| Source | Current evidence / update | Access, rate, cost and retention gate |
|---|---|---|
| UST | daily par yields XML; real 2026 capture/restore, 227 observations each | official public endpoint, one request per proof CI, no key/paid call; date observed not original publication clock; persistent production not verified |
| KRX KOSPI/KOSDAQ | prior fixed-date schema tests, daily closing data | official Open API, published 10k/day reference from #138; noncommercial/third-party redistribution restrictions; exact rights, retention and latest close parity unresolved |
| Massive | prior AAPL/IBM schema test, Basic EOD timing after next NY midnight per provider | published Basic 5 requests/min reference; actual account tier, costs, use/retention terms and quote parity unresolved |
| OpenDART | dated #171 public filing evidence | official filings/API, no new authenticated call; quotas, retention and current valuation freshness need confirmation |
| SEC EDGAR | public filings and company facts, no fresh collection | SEC fair access maximum 10 requests/sec, identified contact User-Agent; no private credentials; verify content-specific rights and filing vintage |
| FRED/ALFRED | existing research, no fresh authorized call | API and per-series rights, vintage and terms including AI-related restrictions; no raw licensed series sent to AI; actual storage rights and key/quota unverified |
| BLS | #148 bounded probe prior, latest duty report NOT_RUN | published v1 unregistered 25 requests/day, 10 years and 25 series per query reference; official release schedule, first vintage/revisions unverified |
| BEA | official API candidate, no new collection | API registration and exact quota/cost/rights not verified; use published releases, verify revisions |
| BOK ECOS | official API candidate, no new collection | key/terms/limits and actual access unverified; release calendar/vintage required |
References: https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml ; https://openapi.krx.co.kr/ ; https://massive.com/ ; https://opendart.fss.or.kr/ ; https://www.sec.gov/search-filings/edgar-application-programming-interfaces ; https://fred.stlouisfed.org/docs/api/terms_of_use.html ; https://www.bls.gov/developers/api_faqs.htm ; https://apps.bea.gov/API/ ; https://ecos.bok.or.kr/ .
All sources: keep source/observation/publication/capture/revision/quality distinct; unavailable timestamps remain unknown, never infer publication from observation. Validate source identity, currency, adjustment and exchange session, no price fallback as authoritative, independent comparable closing quote and issuer/corporate actions required. Full historical rights/survivorship coverage unverified. No blanket acquisition authorized. 

## 3. Reproduction and scoped deployment preparation
Use a clean verification checkout of #173 tested executable commit; do not switch an existing production checkout.
```sh
python -m pytest --version
for suite in workbench vault reference macro duty capabilities institutional valuation counter office worker office-register; do
  python scripts/qt_release_offline.py "$suite" || exit 1
done
```
CI Python 3.12, requests, urllib3, pytest. See exact Docker build and non-root tests in successful job 141222875477. Build on isolated verification runner, not live VPS; no API calls in offline suites. Public Treasury proof already executed in CI (one official GET per run), do not schedule automatically.
Deployment candidate: existing private office verification service or isolated existing VPS after audit and independent security review. Do not replace source or deploy until approved. Capture old deployment id/commit/config variable names (not values); approved persistent storage outside checkout with app UID owner, dir 0700/file 0600, encryption/backup verified. Use existing secret facility for OFFICE_ORIGIN and OFFICE_ACCESS_TOKEN; never echo values. QT_MANUAL_PORTFOLIO_ENABLED defaults disabled; set 1 and QT_MANUAL_PORTFOLIO_DB only after private storage authorization; QT_TREASURY_ARCHIVE_DIR only with verified private archive. No IPS activation/trading permission. No unapproved new cost. Existing service image test not browser or network/TLS acceptance.
Treasury collection and data restore: use same Vault adapter, explicit capture CLI and authorized directory; inspect exact successful CI command for syntax. Actual scheduler linkage is not implemented by this deployment plan.
Start order after approval: private disk/backup verification -> isolated data collection -> authenticated office -> owner manual entry and readback -> independent risk/committee verification -> scheduler/report receipt -> elapsed tests. Smoke test wrong origin, unauthenticated read/write, stale revision, backup restore, missing archive, no order route. Confirm iPhone Safari on existing Field/Lab/Office navigation. Stop on any failure. Rollback redeploy exact prior image/config only with approved operator; preserve new DB, do not overwrite or destroy journal; restore into separate new private path, validate before approved pointer change.
 
## 4. Owner workflow (after verification deployment, not available in current old build)
Office -> manual portfolio -> input position quantity, average and manual mark with as-of, cash and FX; save/read back. Transactions subpage records BUY/SELL/DEPOSIT/WITHDRAWAL/DIVIDEND/FEE/VOID; correction requires revision, no destructive deletion. Data manual, not broker verified; do not interpret snapshot plus journal as independently reconciled PNL. Do not enter real data until storage approval. Backup command in manual_portfolio.py CLI: inspect --help, use backup to a new private destination; restore by verifying/copying to separate new DB via backup, never overwrite. Confirm journal integrity. No automatic trading. For research, blocked data must remain visible as blocked; do not bypass approval. User acceptance and independent security pending.
 
## 5. Release gates
D3 policy activation, lawful data and F08 10 trading sessions, independent security review, actual portfolio and analysis E2E, 24h/72h/7d operation and recoverability, verified spend controls, final Founder approval. Track in integration ledger. No release approval request until all mandatory criteria satisfied. No background development or current new deployment claimed.
