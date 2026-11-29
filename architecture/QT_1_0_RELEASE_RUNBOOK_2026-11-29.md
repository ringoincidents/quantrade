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

## Operational transition supplement — 2026-11-29 (tested f48a66fc2bf6bc1d36bb50292e0494e1bad2a3e1)
Do not provision new infrastructure or install/activate without explicit scoped approval. Existing Vultr is preferred storage candidate, current Railway has no volumes. Need reliable host encryption-at-rest evidence (provider attestation or encrypted mapped filesystem; permissions alone insufficient). Inspect authorized terminal, no raw secrets or private records:
```sh
nproc
free -m
df -h / /opt /var/lib
lsblk -o TYPE,FSTYPE,SIZE,MOUNTPOINTS
findmnt -no FSTYPE,OPTIONS /var/lib
git -C /opt/quantrade rev-parse HEAD
systemctl list-timers --all --no-pager | grep -E 'quantrade|qt-'
for u in qt-public-duty.timer qt-operations-audit.timer qt-audit-hq-prepare.timer squid.service; do
  systemctl show "$u" -p ActiveState -p SubState -p UnitFileState --no-pager
done
```
Return metadata only, redact identifying mount names if needed; do not paste keys, environment, account IDs or raw database. Existing units unchanged. Inspect billing via authorized console, CI usage as well. A TLS ingress and authenticated minimum-scope remote service transport must be verified; do not expose SQLite or weaken owner mode to share across hosts.

### Candidate verified storage configuration (not applied)
Isolated checkout of tested commit, use existing host only after resource, encryption, backup and security approval. Use distinct non-overlapping private directory paths, owner-specific 0700, files 0600. Office manual settings QT_MANUAL_PORTFOLIO_ENABLED=1 and QT_MANUAL_PORTFOLIO_DB only after authorization; QT_BLS_REFERENCE_DB and QT_TREASURY_ARCHIVE_DIR point to approved market directories. Application rejects overlapping directories; does not prove encryption. Existing market duty (qt-duty service) can set QT_PUBLIC_ARCHIVE_ENABLED=1 and QT_PUBLIC_ARCHIVE_ROOT to authorized market-only directory under its StateDirectory; pre-create treasury and bls subdirectories owned by service uid mode 0700. Use same existing UST/BLS schedule and raw payload, no second provider request. Do not give qt-duty access to personal portfolio. If office runs elsewhere or different UID, use reviewed authenticated projection/transport rather than permission relaxation. Market archive read-through transport not implemented across hosts. 
Image verification commands in .github/workflows/qt-release-integration.yml reproduce no-network Docker and separate container restore. Existing CI proof is synthetic. Actual install needs explicit approved host, ingress, storage and cost, with old image/checkout/units captured before switching; preserve scheduler #148 and squid. Prefer separate verification checkout; no overwrite existing active /opt/quantrade. Disable or revert only the approved new pilot and restore exact previous config if failure, preserve all new data in private backup.
 
### Continuous evidence
After authorized install and timestamped activation, run existing public duty and independent audit timers; inspect actual source and audit SQLite ledgers. Read-only command:
```sh
python verification/operations-duty/elapsed_evidence.py \
  --source-db /var/lib/qt-public-duty/public.sqlite \
  --audit-db /var/lib/qt-operations-audit/audit.sqlite \
  --approved-start-epoch APPROVED_START_UTC_EPOCH
```
CLI uses real clock. Start epoch must be separately recorded; no backdating. Requires completed scheduled source slots with archive evidence and handoffs, audit PASS records no gap >20 minutes, elapsed duration. This is limited public-reference pilot evidence, not full 1.0 acceptance. F08 10 trading sessions separate unchanged. User should not confuse previous 11:27 pilot activation with new archive-enabled start.
 
### iPhone acceptance (not yet available)
After scoped deployment return actual verified URL from authorized deployment. Confirm login, existing navigation, no synthetic NAV, enter disposable non-sensitive test data, verify save/reload, correction conflict, performance blocked when incomplete, no account/order permission, logout and expiry, restart+restore of synthetic data; only after separate private-storage acceptance use personal data. No old URL claimed as new version.


## Residual directive supplement — tested a0f406ef8b4bbfb5a7965a0d944362806e3143a0
No install authorization in this document. Exact executable [CI 46227057180](https://github.com/ringoincidents/quantrade/actions/runs/46227057180) and P1 46227057185. Latest policy references #174 ad19749b5997eed764a4c3f32364a75480f8629c (all inactive). Reproduce only on an isolated checkout, verify HEAD and workflow before use:
```sh
git rev-parse HEAD
for suite in workbench vault reference macro duty capabilities institutional valuation counter office worker office-register; do
  python scripts/qt_release_offline.py "$suite" || exit 1
done
```
See CI jobs public-fx-roundtrip, public-treasury-roundtrip, public-bls-roundtrip and office-image-verification for exact bounded capture/restore and no-network container test; don't run as new schedule. H.10 archive reference is optional via QT_FX_REFERENCE_DB (approved market-only directory, no personal DB path overlap); last observation not live trade FX. SEC requires legitimate contact and source access, no dummy contact; 4MB limit may block large issuer, do not weaken blindly. ALFRED/ECOS/BEA rights and entitlement explicitly required, existing keys never printed. No new data acquisition permission. 
Migration 5 for existing Institutional DB is forward-only: rehearse on separate verification backup with original schema and current schema, run institutional tests and direct SQL guard regressions, never execute on existing live file without approval. Keep prior binary/config and pre-migration backup; rollback via separate restored copy, verify journal/evidence and ensure new work not silently lost, change pointer only with operator authorization. Do not drop guards or delete VETO records. Manual journal FX, split, tax extensions are owner-entered and unverified; require sample reconciliation, wrong rate/cash/quantity rejection, no default actual benchmark. Do not expose personal data before accepted encrypted mount. 
Current plan still lacks complete authenticated cross-host receipt/lease and full Holdout/independent monitoring integration. Distinct service users, network/TLS identity, minimal scopes, persistent replay protection, storage capacity and backup restore evidence must be verified before any deployment; do not substitute broad file permissions or open DB access. Existing #148 timers and production services stay untouched. Founder metadata command in preceding supplement remains applicable; no secret values. Actual resource sizing and approved rollback target pending metadata. Mobile test must use verified deployed build, not old URL. 24h/72h/7d/F08 gates remain prospective; no activation during this development directive.


## Vultr low-resource verification package — 2026-11-29, tested executable 3a73246231cb13a14a02210e4754f66d3f9999b8
Founder read-only inventory supersedes resource-unknown parts above. 1 vCPU, 950MiB RAM / 790MiB available, 13GB free ext4, Docker absent, existing charge $5, automatic backup disabled and encryption unknown. Existing systemd/Squid stays untouched. This is a staged candidate and NOT installation approval. Exact latest CI 46228690071 and P1 46228690118 success.

### 1. Only outstanding live incident metadata — safe now
Existing deployed code 26db2cb7..., no new checkout needed for this read-only command. Run as authorized qt-duty user (sudo only if operator authorized). Does not create DB, output bodies, credentials or private asset values:
```sh
sudo -u qt-duty python3 -B - <<'PY'
import sqlite3,json,datetime
from pathlib import Path
for path,table,cols in [
 ("/var/lib/qt-public-duty/public.sqlite","hq_outbox","digest,hour,attempted,comment_id"),
 ("/var/lib/qt-audit-hq/outbox.sqlite","audit_hq_outbox","at,fingerprint,comment_id")]:
 try:
  db=sqlite3.connect(Path(path).as_uri()+"?mode=ro",uri=True,timeout=5)
  db.execute("PRAGMA query_only=ON")
  print(table, "unknown_count", db.execute("SELECT count(*) FROM "+table+" WHERE state='DELIVERY_UNKNOWN'").fetchone()[0])
  for row in db.execute("SELECT "+cols+" FROM "+table+" WHERE state='DELIVERY_UNKNOWN' LIMIT 30"):
   print(json.dumps(dict(zip(cols.split(","),row))))
  db.close()
 except sqlite3.Error:
  print(table,"READ_UNAVAILABLE")
PY
```
If unavailable, preserve BLOCKED; do not change permissions or restart. Compare full digest and UTC attempted timestamp against #150 comment 7249851127 (remote UTC 03:07:05, digest 706f7265baaa8198b1faef59f6b8f7ff32f593983e330f089a63a1700213d71f). Confirm original configured publisher ID/which actor performed the POST, no token. If journal records timeout/auth/network/response error, report fixed reason only. No remote match does not prove non-delivery. Audit exit2 means completed finding; exit1/timeout/systemd failure are different. Keep existing historical audit rows. No SQL UPDATE, delete, exit-code suppression, repost or fake receipt.

### 2. Capacity and placement (planning caps, not measured workloads)
Use native Python/systemd, no Docker on VPS. Existing units each MemoryMax=128M, CPUQuota=20%, oneshot, retain. Proposed isolated verification one at a time <=128MiB, <=20% CPU, up to 300s test limit. Receipt listener optional cap 64–128MiB, CPU 10–20%, TLS ingress resources unmeasured. Start no extra permanent services until measured; preserve >=300MiB available RAM, stop new pilot if sustained swap/CPU starvation or existing proxy latency/health changes. Test suite full dependencies may require higher resources; run heavy tests in existing CI not VPS. Target disk allocation: <=1GB staged checkout + optional verified Python deps, <=2GB public data and ledgers, <=2GB rotation/verified backup copies, <=1GB logs/staging; retain >=5GB free, actual sizes monitored; these are caps not guarantee. Do not delete existing data to fit. No new recurring fee requested; actual CI/shared hosting charges not verified. Existing $5 user-reported bill not an estimate of future bill.
- Existing /opt/quantrade and /var/lib/qt-public-duty, /var/lib/qt-operations-audit, /var/lib/qt-audit-hq preserved.
- Candidate separate /opt/quantrade-verify-<SHA>, /var/lib/qt-verify-public (0700 service-specific), /var/lib/qt-verify-backup (separate restricted destination), separate encrypted personal mount path only after encryption and backup accepted; DB files 0600, no shared raw DB across users/hosts. Never give public duty access to personal data. ext4 does not attest encryption. Backups must be encrypted for personal data, key recovery and off-host recovery verified; same disk copy is not disaster recovery. No real personal data until separate verified encryption, access/restore and approval.
- Railway existing UI remains stateless; previously no volume. Prefer Vultr persistent storage and authenticated scoped projections/receipt API, not broad filesystem permissions or raw SQLite transfer. Current typed receipt listener binds loopback and requires independently approved TLS termination. No public exposure before TLS/identity/network/rate limit review. Receipt receiver on Railway cannot be called durable without accepted persistent volume or approved durable Vultr callback; no paid volume purchased. Existing HMAC prototype not canonical Holdings acceptance; use distinct request/receipt keys and actual scope/recipient validation.

### 3. Staged install and tests (DO NOT RUN UNTIL Founder approval)
Use authorized operator, approved repo access and distinct test uid, no credential in command line or logs. No package installation, systemd changes, activation or production mutation in current directive. Check Python version vs CI 3.12; Ubuntu runtime version not verified. If dependencies missing, stop and quote needed changes; never silently apt/pip install. Existing code and DB remain unchanged. Example commands for approved isolated staging, not live:
```sh
SHA=3a73246231cb13a14a02210e4754f66d3f9999b8
VERIFY=/opt/quantrade-verify-$SHA
# Operator must preapprove location/owner and verified repo access.
git clone --no-checkout https://github.com/ringoincidents/quantrade.git "$VERIFY"
git -C "$VERIFY" checkout --detach "$SHA"
test "$(git -C "$VERIFY" rev-parse HEAD)" = "$SHA" || exit 1
cd "$VERIFY"
python3 --version
python3 -B scripts/qt_release_offline.py duty
# Remaining suite runs in CI or approved isolated test Python environment.
# Do not run a live public API probe as part of this staging.
```
For approved one-shot fixture run, using an authorized dedicated uid and root-managed staging checkout, use `systemd-run --wait --collect --property=User=qt-verify --property=MemoryMax=128M --property=CPUQuota=20% --property=RuntimeMaxSec=300 --property=NoNewPrivileges=yes --property=ProtectSystem=strict --property=ProtectHome=yes --property=PrivateTmp=yes --property=RestrictAddressFamilies=AF_UNIX --working-directory="$VERIFY" /usr/bin/python3 -B scripts/qt_release_offline.py duty`. Do not install or enable timers. This presumes user qt-verify exists after approved provisioning; no automatic creation. Offline CI is the main regression proof. Verify existing Squid and three timers still active after authorized test. No service restart required. Stop on low-memory, permission or dependency failure.

### 4. Incident readback and recovery — after scoped approval
Staged new script can inspect all three existing ledgers read-only (authorized user):
```sh
python3 -B verification/operations-duty/hq_incident.py --source-db /var/lib/qt-public-duty/public.sqlite --audit-db /var/lib/qt-operations-audit/audit.sqlite --audit-outbox /var/lib/qt-audit-hq/outbox.sqlite
```
For approved read-only GitHub check use `QT_HQ_EXCHANGE_ENABLED=1 python3 -B verification/operations-duty/hq_bridge.py --db /var/lib/qt-public-duty/public.sqlite reconcile --digest REVIEWED_DIGEST --publisher-id APPROVED_ID --token-file APPROVED_OWNER_ONLY_FILE`. This action GETs /user and bounded issue comments; no DB mutation/POST. If evidence not exactly verified, stop. After separate explicit write approval, preserve consistent SQLite backup (use SQLite backup API read-only source, new restricted destination, integrity check; no copy of open DB) and record reviewed digest/comment ID. Only then under same existing process lock use `QT_HQ_EXCHANGE_ENABLED=1 QT_HQ_RECOVERY_ENABLED=1 python3 -B verification/operations-duty/hq_bridge.py --db /var/lib/qt-public-duty/public.sqlite apply-reconcile --digest REVIEWED_DIGEST --comment-id REVIEWED_COMMENT_ID --publisher-id APPROVED_ID --token-file APPROVED_OWNER_ONLY_FILE`. Script creates new audit/receipt tables and commits reconciliation atomically; do not run without approval. Check receipt, no duplicate remote comments, previous attempted time retained, then wait for next naturally scheduled audit (no timer change). New audit should no longer find that row if valid, but other findings remain; separate audit outbox and actual canonical Holdings recipient acknowledgement must be verified; close only after independent scoped review and recorded corrective evidence. No auto retry if ambiguous. Current live old code does not include these actions; use tested isolated checkout only when approved.
 
### 5. Receipt endpoint and private app verification
Candidate `receipt_transport.py --db APPROVED_PUBLIC_DB --request-key-file APPROVED_FILE --receipt-key-file APPROVED_FILE --port 8091` with QT_RECEIPT_VERIFICATION_ENABLED=1, only after authorized persistent public store and TLS proxy. Loopback only, no public listener, two keys owner-only, separate direction; client requires HTTPS fixed route /internal/v1/qt-public-receipt, no redirects. Test synthetic report, repeat same ID/restart, expire request/new ID without duplicate report, wrong key/modified report/receipt rejects. Sender record stored separately. Actual reverse proxy/TLS and worker integration not yet implemented; no deployment or real route claim. Never expose receipt API on Squid or change Squid. For existing Office use separate verified URL/build and configuration, require encrypted owner DB and accepted backup before enabling manual portfolio/expense store; no real account. SQLite migration 5 only on verified copies. Backup and rollback: preserve exact old deployment SHA/config names and untouched /opt/quantrade, use SQLite backup to a new directory and verify integrity, no overwriting active ledger; if candidate fails terminate only verification process and preserve staged DB; if approved future deployment failed, authorized operator reverts to exact prior build/config and separately verified DB copy, no loss of post-migration events; no automatic restart. Actual restore/rollback not yet performed on VPS.

### 6. Founder mobile acceptance after approved deployment
Actual verification URL not yet available, don't reuse old URL as new build. iPhone Safari: auth and expiration, Field/Lab/Office existing nav, quote source/as-of/blocked states, synthetic non-sensitive manual input then transaction/cost revision/reload, no fabricated real data or automatic order, wrong-origin denied, restart data retention, no other users' data/cache, HQ transport and recipient state explicitly distinct. Only after storage/security acceptance enter private data. Separate independent security, actual canonical receipt and real market E2E required; 24h/72h/7d and F08 10 trading sessions remain prospective. Final release request premature.


## Staged verification execution sequence — executable c1b9b25ab4629b5325691d50c9b629deea8016da
Prior Vultr observations retained. New tested host preflight and stage_fixture.py are candidate controls, not authorization. Latest CI 46230986535 and P1 46230986499 SUCCESS. No server mutation yet.

### 1. Read-only inspection and preserve existing state
Use previously supplied HQ metadata query; no need to re-survey CPU/RAM/disk. Check current availability immediately before any approved staging. Record only unit names/states and commit, not secret values. Original /opt/quantrade and all three existing DB directories, timers and Squid untouched. Do not run git pull, systemctl enable/restart, apt install, Docker install, or any mutation before separate approval. Verify Python executable/version, cryptsetup/age availability only using command -v, and operator-confirmed service accounts. No actual receipt endpoint yet. 
```sh
git -C /opt/quantrade rev-parse HEAD
systemctl is-active qt-public-duty.timer qt-operations-audit.timer qt-audit-hq-prepare.timer squid.service
command -v python3.12 || true
command -v cryptsetup || true
command -v age || true
```
If actual old SHA or service caps/health differ, stop verification admission, investigate separately. Existing audit exit2 is a finding, not proof of process crash. Do not suppress.

### 2. Resource envelope
Existing 3 oneshot services each MemoryMax=128MiB/CPUQuota=20% per checked code. Conservative incremental maximum 384MiB / 60% CPU. Require current MemAvailable >= 384+96+300 = 780MiB, one candidate fixture only MemoryMax=96MiB/CPUQuota=20%/TasksMax16/runtime120s; leave 300MiB RAM and 20% CPU headroom under cap assumptions. Founder observed 790MiB, only 10MiB headroom above conservative gate; not permission to assume current resources or run concurrent permanent services. Existing Squid memory/CPU accounted only through observed baseline, not a guaranteed cap. Measure health/latency, RSS and swap before/during/after on approved host; stop candidate only if capacity/health fails. Do not run full CI on VPS. Disk cap initial 1GB checkout/staging, 2GB public data, 2GB rotated backups, 1GB logs/temporary, retain >=5GiB free; staging preflight requires >=6GiB free. No disk deletion to make room. Measure actual cost separately. Existing $5 bill user-reported, no new recurring fee committed.

### 3. Approval-gated isolated checkout and native fixture
Only after explicit scoped verification permission, approved repo access and root-managed directory/account provisioning. Use exact SHA below; do not use existing live checkout. Commands illustrative operator sequence; do not run now. Root-managed staged checkout readable by qt-verify, no write access; dedicated unprivileged qt-verify UID must not equal qt-duty. No secret command-line args. Python baseline 3.12 pinned to CI; no dependencies installed for selected fixture stdlib; actual Ubuntu Python version unverified. If absent, stop for approved environment change.
```sh
SHA=c1b9b25ab4629b5325691d50c9b629deea8016da
VERIFY=/opt/quantrade-verify-$SHA
test ! -e "$VERIFY" || exit 1
# Authorized operator using approved repository access, new path only.
sudo git clone --no-checkout https://github.com/ringoincidents/quantrade.git "$VERIFY"
sudo git -C "$VERIFY" checkout --detach "$SHA"
test "$(sudo git -C "$VERIFY" rev-parse HEAD)" = "$SHA" || exit 1
# Only if service account creation separately approved and absent:
# sudo useradd --system --no-create-home --shell /usr/sbin/nologin qt-verify
sudo python3.12 -B "$VERIFY/verification/operations-duty/stage_fixture.py" --checkout "$VERIFY" --sha "$SHA"
# Requires preflight PASS, real approval reference and operator authorization:
# sudo python3.12 -B "$VERIFY/verification/operations-duty/stage_fixture.py" --checkout "$VERIFY" --sha "$SHA" --run-fixture --approval-ref APPROVED_REFERENCE
```
Expected: read-only check outputs bounded metadata and reasons; explicit run only invokes fixed transient qt-verification-fixture.service, no timers enabled, no network (AF_UNIX and PrivateNetwork), clean env, synthetic duty tests; exact path, root ownership/permissions, Git head/clean state, existing memory/CPU caps, timer/Squid state and dedicated UID checked. Test launcher command construction passed CI; actual host execution not tested. If resource/permission or runtime mismatch, no run, record reason; do not widen caps to force pass. Failure can stop only candidate unit `sudo systemctl stop qt-verification-fixture.service` after operator confirms unit identity; existing services unchanged. No private data in fixture. 

### 4. Private storage option decision (proposed, not yet accepted)
Compare:
- filesystem permissions alone: low overhead, no encryption at rest, NOT ACCEPTABLE for real private financial data;
- application-level column encryption: key handling in app, difficult SQLite temp/log/backup coverage, larger changes and residual metadata exposure;
- separate file-backed LUKS2 filesystem on existing ext4: no new volume purchase, strong at-rest boundary while closed, transparent SQLite, requires available cryptsetup/device-mapper, manual unlock after reboot, host root can access mounted data, disk capacity/backup key burden;
- full root-disk encryption: affects existing boot/Squid/timers, migration/recovery and downtime, not recommended on current VPS without dedicated plan.
Recommend file-backed LUKS2 private-only mount, dedicated uid and separate encrypted off-host backup (age recipient-encrypted archive or approved equivalent), manual unlock with passphrase outside server, no key on same root disk, no private data if mount closed. This is a design recommendation, not proof actual encryption, no password/key generated or installed. Compare available tools and approved backup destination first; off-host existing offline storage must be verified independently, same-host copy alone insufficient. Candidate 512MiB–1GiB initial container subject to actual allocation/backup headroom; do not use real personal data until restore and access tests accepted. Keep public market DB separate with rights/retention. Never mount unencrypted personal DB on Railway or copy raw private SQLite to GitHub. No automatic restart/unlock, no actual private input yet.
Only after explicit encryption/provisioning approval, operator must create a NEW exclusively named backing file in a root-owned 0700 directory outside repo, reserve disk with fallocate (not sparse), verify no existing file/map/mount, use cryptsetup luksFormat --type luks2 on that new file ONLY, cryptsetup open to new dedicated mapper, mkfs.ext4 ONLY on new mapper after matching backing device, mount to dedicated private path; set directory 0700 dedicated private service uid and SQLite 0600; never format root device or existing volumes. Manual interactive passphrase (no command/env/log). Actual command sequence must be reviewed against host device identity before execution; deliberately no unattended destructive install script. On close: stop only authorized private verification app, consistent backup, unmount, cryptsetup close. On reboot: verify exact mapper mount, manual unlock then approved app start; otherwise disabled. Test with synthetic files, deny unrelated UID, verify unmounted access and encrypted backup restoration using new separate test mount. Backup encryption recipient/private key recovery tested offline; never transmit private key. Use SQLite backup API, integrity_check and ledger hash verification, encrypt only within approved encrypted workspace and transfer ciphertext to approved off-host store. Preserve old copy until tested; recovery into NEW path, never overwrite live DB. Actual storage/restore/backup acceptance pending.

### 5. Existing HQ and Holdings, approved readback only
Follow prior public-outbox reconcile commands. For separate audit outbox, exact new staged code supports:
```sh
# Read-only only after approved GitHub read scope and staged checkout:
# QT_HQ_EXCHANGE_ENABLED=1 python3.12 -B verification/operations-duty/audit_bridge.py --audit-db /var/lib/qt-operations-audit/audit.sqlite --outbox-db /var/lib/qt-audit-hq/outbox.sqlite reconcile --at REVIEWED_EPOCH --publisher-id APPROVED_ID --token-file APPROVED_OWNER_ONLY_FILE
```
Missing legacy attempted time -> ADDITIONAL_EVIDENCE_REQUIRED, cannot apply. For newer recorded-attempt rows unique unchanged match, separate recovery approval + verified backup + exact comment ID required; use same command with apply-reconcile, QT_HQ_RECOVERY_ENABLED=1, --comment-id; no blind retry or SQL change. Re-audit naturally; verify receipt plus actual canonical recipient and independent closure separately. For canonical Holdings, use existing CEO proposal feed and authenticated outcomes routes; do not start old workflow (main publish side effect). New projection only drafts/checks, no canonical authority. Need approved isolated cross-repo runtime/test DB and auth route, no duplicate engine. Actual TLS host integration still blocked; local two-process proof includes cert rejection, restart/dedup. Receiver and sender stores must remain distinct from private financial data. No live port exposed; do not use existing Squid as improvised inbound TLS. 
### 6. Subsequent verification deploy and rollback gate
Only after approved TLS/network, qualified independent security, accepted persistent encrypted backup/storage, actual rights and canonical service integration: run existing public-source and synthetic portfolio tests on separate staging stores, apply Institutional migration5 only to verified copy (not production), verify auth/mobile, real data source/as-of, error/unknown state, no real order/API spend, restart/restore. Existing Railway no verified persistent volume; approved Vultr API projection and separate owner app path still needs implementation and host test. No current integrated verification URL. Do not present old URL as this build. Stop only isolated service, preserve staged ledgers, revert exact staged binary/config pointer and restore into new path if authorized; original code and timers untouched. For eventual actual production deployment separate Founder approval, prospective 24/72/168h and 10 F08 sessions, no backdate. Actual service launch, canonical cross-host flow and full end-to-end acceptance not ready; this package is executable for isolated fixture, not all-service deploy.


## Service linkage staged package extension — executable 951f1776f08db62a2b90135d973583427bb6d00b
Latest tested executable: CI 46240400682 (16/16), P1 46240400730 both success. This extends prior fixture-only instructions, not authority or a fully runnable production deployment. The previous checkout SHA and migration5 instruction are superseded for NEW staged copies only by this executable and migration6. Keep original checkout, units, databases, timers and Squid untouched. Approval before any host mutation.
### Native stage boundary
Use prior stage_fixture.py exact checkout admission at /opt/quantrade-verify-951f1776f08db62a2b90135d973583427bb6d00b. One service at a time. Proposed office unit verification/operations-duty/qt-verify-office.service and office-verification.env.example are native candidate, disabled; dedicated qt-verify-office, localhost:18080, 96MiB/20% CPU/16 tasks, runtime 300 sec, no Install. Root-only env file; staged current symlink /opt/quantrade-verify/current must point only to approved new checkout and must not overwrite any existing object; never point /opt/quantrade to it. No external TLS endpoint or actual iPhone URL yet; office existing origin allowlist requires approved HTTPS Railway origin. No actual dependency installation or systemd start done. Verify Python 3.12 and dependencies in isolated approved environment; fail rather than install unapproved software. Confirm current unit caps and active state, new unique account/path, staging root ownership, unit security config, available RAM >=780MiB and disk free >=6GiB. Start only after separate permission and preflight; stop only candidate unit, no enable. Check RSS/MemoryCurrent/MemoryPeak, CPUUsageNSec, swap delta, MemAvailable, free space, existing timer and Squid health, local HTTP response latency/error and journal (no secret dump). Conservative proposed stop conditions: MemAvailable <300MiB, swap +64MiB, disk free <5GiB, memory limit hit, service errors/latency regression (measure baseline first; local read p95 target <=1s candidate only), existing service degradation, path/permission mismatch, or runtime expiry. Do not raise resource cap without approval. 790MiB historical available is merely 10MiB above conservative gate. No concurrent permanent services assumed.
### Public projection
Only for isolated approved staging: configure existing duty archive dispatch with a new public-only directory and explicit QT_PUBLIC_OFFICE_PROJECTION_ENABLED=1, QT_PUBLIC_OFFICE_PROJECTION_FILE=/srv/qt-verify-projection/duty.json and QT_PUBLIC_OFFICE_PROJECTION_ENV=SCENARIO (fixture) or PUBLIC_REFERENCE (only approved public inputs). See public_duty.py/office_projection.py. Producer owner-only or approved shared read group, setgid directory 2750 with no unauthorized writers, file 0600/0640; consumer QT_PUBLIC_OFFICE_PROJECTION_FILE and QT_PUBLIC_OFFICE_PROJECTION_UID exact producer numeric UID. Never point to private DB. Existing Field and Office consume readback verified hash and archive evidence; absent/stale/corrupt status visible, unknown HQ count not zero. No remote Railway forwarding configured, no timer changes. Approved public provider requests only when explicitly permitted; run synthetic tests first.
### Private store reboot/backup
Private owner route disabled by default. Only after separate actual storage acceptance: QT_PRIVATE_STORAGE_ACCEPTED=1, QT_MANUAL_PORTFOLIO_ENABLED=1, QT_PRIVATE_MOUNT_ROOT, QT_PRIVATE_LUKS_UUID (exact configured UUID, see env example), QT_MANUAL_PORTFOLIO_DB in owner child. Verify exact expected LUKS2 mapper/ext4 mount/device and owner directory 0700; do not create missing private path under root. Underlying root-owned inaccessible/non-writable mountpoint is required; check locked state and namespace in real synthetic mount. No auto unlock or key on same root disk; server reboot can continue public duties, owner routes fail closed until authorized manual unlock and re-check/restart of candidate. Root can access open mount; not protection against compromised privileged admin. No repeated unlock needed per normal web request. Actual device-mapper and reboot acceptance not performed.
Recommend separate file-backed LUKS2 plus recipient-encrypted off-host backup. Existing age option remains candidate; tested implementation is standard OpenSSL CMS AES-256-GCM (authenticated ciphertext) with certificate SHA pinned. No new real key generated. On approved offline workstation maintain encrypted recovery private key and independently backed up passphrase/recovery material in separate locations; certificate alone may be on VPS, private key never on VPS or beside off-host ciphertext. Key loss without recovery means ciphertext unrecoverable. Server loss: provision separately approved replacement encrypted store, recover from independent ciphertext and separate key, verify ledger integrity, compare last backup timestamp and RPO; no claim actual external storage or recovery verified.
After separate backup approval only, use encrypted_backup.py --help and exact CLI; QT_PRIVATE_BACKUP_ENABLED=1 plus accepted mounted destination/source gate, encrypt from owner SQLite to new ciphertext path with approved certificate and SHA256. Restore on isolated approved encrypted workspace with separate offline key/cert and new destination; never replace original. Synthetic encryption/restore/altered ciphertext/no-overwrite CI succeeded; no actual owner backup made. Plaintext staging only inside encrypted mount; verify no plaintext off mount, restore ledger/integrity and wrong-key rejection on actual host before acceptance. Stop candidate before unmount; no automated destructive formatting.
### Holdings / canonical workflow
Prepared private cross-repo probe uses exact Holdings c63801e033af838718b3b43cbd05ace935a6d651, authorized clean checkout only, isolated local in-memory DB:
```sh
python3.12 scripts/qt_holdings_contract_probe.py /approved/isolated/holdings-checkout
```
Read script CLI before invoking; no network publication, no operational feed. Local git DNS unavailable and no cross-repo CI credentials authorized, so probe not run. It verifies canonical proposal receipt and fixture initiative/work ledger only; must extend to actual isolated Work assignee acceptance/Artifact/review/remediation/closure. Existing HQ unknown remains open; previous recovery constraints unchanged. No timestamp guessing or repost.
### Rollback and release
Migration6 on NEW verified database copies only. Preserve prior immutable code/config and verified backup. If staged service fails, stop only candidate, keep old services untouched, retain audit and failed state. Do not replace active DB, do not re-enable old/new timers. No actual integrated deployment URL; iPhone acceptance remains prospective after approved authenticated TLS. All 18 release criteria remain unchanged, actual elapsed periods prospective. Package partial, not ready for unrestricted deployment.
