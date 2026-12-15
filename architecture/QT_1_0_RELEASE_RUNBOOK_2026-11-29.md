# QuanTrade STAGE A — CURRENT sole operator runbook (2026-11-30 KST)
Status: CI PASSED / A0 REVIEW AND HOST-COST GATES / DEPLOYMENT HOLD. This document is not authorization. Historical runbooks are archived separately and are not executable. No main merge, existing service change, new payment, actual account, private data, trading, paid AI or policy activation.

## 1. Exact executable and CI evidence
Pin detached executable SHA **2089e776c28c8cda0be7c9fc4eaa613aa11637f6** on both Vultr and Railway. Do not follow branch HEAD. Integration run [46412930810](https://github.com/ringoincidents/quantrade/actions/runs/46412930810) 19/19 success; P1 [46412930456](https://github.com/ringoincidents/quantrade/actions/runs/46412930456) success. Exact Python 3.14.4 Duty 94 tests (141828206416), public Office 134 (141828207049), full Office 144 (141828207052, isolated urllib3==2.8.0); baseline 3.12 full Office 144 (141828206790), all other baseline jobs pass. Actual loopback mTLS, rejected missing client cert/wrong host, idempotent durable signed receipt, scaled 5m synthetic portfolio and blocked routes passed. Prior 8019f39f run 17/18 failed missing broker dependency; 60591221 19/19; 03ccf2d5 three Office jobs failed on mTLS path variable shadow; corrected in exact executable above. No real host/network acceptance inferred from CI. Concurrent SEC research commits preserved and not activated.

## 2. Approval, permissions, cost and data scope
A0: read-only checks and independent code/security review, exact CI PASS. A1: separate recorded Founder approval of SHA, 30-minute elapsed isolated test, one new Vultr candidate and one isolated Railway service, specific firewall/port, mTLS, public source scope, cost headroom and expiration. A2: separate approval after A1 passes; max 7 days prospective verification, not permanent service or final operations acceptance. No automatic boot enable; no old timer changes. HQ recovery, Stage B encryption and all research completion are not prerequisites.
Required: existing Vultr authorized SSH/admin, public GitHub read and Railway existing project service management permission. No personal/broker keys or new administrator token needed.
Founder: Railway Hobby $5.50 + Vultr $5/month = $10.50 existing infrastructure, Plus separate, paid external AI $0. Railway public Hobby $5 included usage, RAM $10/GB-month, CPU $20/vCPU-month, egress $0.05/GB (https://docs.railway.com/pricing and https://docs.railway.com/pricing/understanding-your-bill). Proposed 0.128 GB/0.25 vCPU at caps continuously is about $6.28/month compute before egress; sleep/actual use may reduce it. **No incremental charge is not yet proven**. Check workspace remaining credit, old workloads and proposed trial/sustained consumption before approval. Do not change workspace-wide hard cap (may stop existing services), buy volume, upgrade, create paid static IP or use Railway Agent. If headroom cannot be established, hold Railway trial. Public repository standard CI was used; additional GitHub billing not independently verified. No paid runner requested.
KRX 15 API types approved 2026-11-28 to 2027-11-27 (Founder evidence); actual types/retention/redistribution/F08 rights and parity unresolved. Massive free key held, no paid subscription. No KRX/Massive calls or keys in A1/A2. UST/BLS public reference, official BLS calendar, fixed public GitHub PR metadata only. Data rights and F08/LS promotion gates intact.

## 3. Vultr read-only precheck (A0)
Do not repeat previously provided server inventory. Recheck volatile resources immediately before A1. No packages installed.
~~~sh
/usr/bin/python3 -I -B -c 'import sys,ssl,sqlite3,fcntl,zoneinfo; assert sys.version_info[:3]==(3,14,4); zoneinfo.ZoneInfo("Asia/Seoul"); zoneinfo.ZoneInfo("America/New_York"); print(sys.version,ssl.OPENSSL_VERSION,sqlite3.sqlite_version)'
free -m; df -h / /opt /srv
systemctl is-active qt-public-duty.timer qt-operations-audit.timer qt-audit-hq-prepare.timer squid.service
for u in qt-public-duty.service qt-operations-audit.service qt-audit-hq-prepare.service; do systemctl show "$u" -p MemoryMax -p CPUQuotaPerSecUSec; done
for u in qt-stage-a-runtime.service qt-stage-a-cycle.service qt-stage-a-send.service qt-verify-office.service qt-verification-fixture.service; do systemctl is-active "$u" || true; done
git -C /opt/quantrade rev-parse HEAD
command -v openssl; command -v git; command -v systemd-analyze
ss -ltn
ip -br addr
~~~
Require MemAvailable >=780 MiB, free >=6 GiB, four existing units active, existing 128 MiB/20% caps, candidates inactive/failed/not installed, system Python exact, unused dedicated TCP port (proposed 8443). Record baseline latency, CPU, swap, disk. Confirm current firewall and actual local bind/public IPv4. Existing firewall implementations differ; independently review exact new rule, connection/rate limits and mutual TLS exposure. No blanket port opening, no Squid change. If safe inbound path from Railway dynamic egress cannot be established, stop. Do not request prior server info again, do not install age or downgrade Python.

## 4. Isolated setup (only A1, root shell)
Set APPROVAL_REF to actual recorded approval in local shell, not invented. No shell xtrace. Abort on any pre-existing target or nonzero step; do not overwrite partially prepared or live files.
~~~sh
set -eu
umask 077
SHA=2089e776c28c8cda0be7c9fc4eaa613aa11637f6
CHECKOUT=/opt/quantrade-verify-$SHA
ROOT=/srv/qt-stage-a-verification
CONF=/etc/quantrade-verify
TLS=$CONF/tls-admin
test "$(id -u)" = 0
test -n "$APPROVAL_REF"
for p in "$CHECKOUT" "$ROOT" /opt/quantrade-verify/current "$CONF/stage-a.env" "$TLS" /etc/systemd/system/qt-stage-a-runtime.service; do
  test ! -e "$p" && test ! -L "$p" || exit 1
done
if ! getent passwd qt-verify >/dev/null; then
  useradd --system --user-group --no-create-home --shell /usr/sbin/nologin qt-verify
fi
test "$(id -u qt-verify)" != 0
test "$(id -u qt-verify)" != "$(id -u qt-duty)"
git clone --no-checkout --single-branch --branch integration/quantrade-1.0-20261129 https://github.com/ringoincidents/quantrade.git "$CHECKOUT"
git -C "$CHECKOUT" checkout --detach "$SHA"
test "$(git -C "$CHECKOUT" rev-parse HEAD)" = "$SHA"
test -z "$(git -C "$CHECKOUT" status --porcelain --untracked-files=all)"
find "$CHECKOUT" -path "$CHECKOUT/.git" -prune -o -type d -exec chmod 0755 {} +
find "$CHECKOUT" -path "$CHECKOUT/.git" -prune -o -type f -exec chmod go+r,go-w {} +
install -d -m 0755 /opt/quantrade-verify
ln -s "$CHECKOUT" /opt/quantrade-verify/current
install -d -m 0700 -o qt-verify -g qt-verify "$ROOT"
if [ ! -d "$CONF" ]; then install -d -m 0700 "$CONF"; fi
install -d -m 0700 "$TLS"
/usr/bin/python3 -B "$CHECKOUT/verification/operations-duty/stage_fixture.py" --checkout "$CHECKOUT" --sha "$SHA"
/usr/bin/python3 -B "$CHECKOUT/verification/operations-duty/stage_fixture.py" --checkout "$CHECKOUT" --sha "$SHA" --run-fixture --approval-ref "$APPROVAL_REF"
~~~
Review root-only immutable checkout and dedicated UID; stop if existing account not suitable. Fixture is bounded/no-network, not full CI on 1GB VPS. No existing operational checkout or DB change.

## 5. New mTLS keys and isolated service (A1)
Set VULTR_PUBLIC_IP, VULTR_BIND and STAGE_PORT to independently reviewed real host values in local shell. They are intentionally not guessed. Only new port and new isolated service may change. Retain root-only CA key; separate client/server leafs. Certificates valid 30 days. Never paste credentials in chat or GitHub.
~~~sh
test -n "$VULTR_PUBLIC_IP"; test -n "$VULTR_BIND"; test -n "$STAGE_PORT"
/usr/bin/python3 -I -B -c 'import ipaddress,sys; assert ipaddress.ip_address(sys.argv[1]).version==4 and ipaddress.ip_address(sys.argv[2]).version==4 and 1024<=int(sys.argv[3])<=65535' "$VULTR_PUBLIC_IP" "$VULTR_BIND" "$STAGE_PORT"
cd "$TLS"
openssl req -x509 -newkey rsa:3072 -nodes -sha256 -days 30 -subj '/CN=QuanTrade Stage A CA' -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign' -keyout ca.key -out ca.crt
openssl req -new -newkey rsa:2048 -nodes -subj '/CN=QuanTrade Stage A Source' -keyout server.key -out server.csr
printf 'basicConstraints=critical,CA:FALSE\nsubjectAltName=IP:%s\nextendedKeyUsage=serverAuth\nkeyUsage=critical,digitalSignature,keyEncipherment\n' "$VULTR_PUBLIC_IP" > server.ext
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 30 -sha256 -extfile server.ext -out server.crt
openssl req -new -newkey rsa:2048 -nodes -subj '/CN=QuanTrade Stage A Railway' -keyout client.key -out client.csr
printf 'basicConstraints=critical,CA:FALSE\nextendedKeyUsage=clientAuth\nkeyUsage=critical,digitalSignature\n' > client.ext
openssl x509 -req -in client.csr -CA ca.crt -CAkey ca.key -CAserial ca.srl -days 30 -sha256 -extfile client.ext -out client.crt
openssl verify -CAfile ca.crt -purpose sslserver -verify_ip "$VULTR_PUBLIC_IP" server.crt
openssl verify -CAfile ca.crt -purpose sslclient client.crt
install -m 0600 -o qt-verify -g qt-verify server.key "$ROOT/tls.key"
install -m 0600 -o qt-verify -g qt-verify server.crt "$ROOT/tls.crt"
install -m 0600 -o qt-verify -g qt-verify ca.crt "$ROOT/tls-ca.crt"
openssl rand -hex 32 | tr -d '\n' > "$ROOT/pull-request.key"
openssl rand -hex 32 | tr -d '\n' > "$ROOT/pull-receipt.key"
chown qt-verify:qt-verify "$ROOT/pull-request.key" "$ROOT/pull-receipt.key"
chmod 0600 "$ROOT/pull-request.key" "$ROOT/pull-receipt.key"
openssl rand -hex 32 | tr -d '\n' > "$TLS/office-access.key"
cat > "$CONF/stage-a.env" <<EOF
QT_STAGE_A_RUNTIME_ENABLED=1
QT_STAGE_A_PUBLIC_ENABLED=1
QT_STAGE_A_RESEARCH_ENABLED=1
QT_STAGE_A_TRANSFER_ENABLED=0
QT_STAGE_A_BIND=$VULTR_BIND
QT_STAGE_A_PORT=$STAGE_PORT
EOF
chmod 0600 "$CONF/stage-a.env"
install -m 0644 "$CHECKOUT/verification/operations-duty/qt-stage-a-runtime.service" /etc/systemd/system/qt-stage-a-runtime.service
systemd-analyze verify /etc/systemd/system/qt-stage-a-runtime.service
systemctl daemon-reload
~~~
Do not enable or start yet. Apply only the independently reviewed new firewall rule after explicit A1, record rule identifier; do not alter existing rules. Runtime: one sequential process, 5-minute tick, 96 MiB/20%/16 tasks, 1800 s max, no extra timer. Stop on available RAM <300 MiB, swap +64 MiB, disk <5 GiB, old service failure, cap hit. UST 07:05/19:05 KST, BLS 07:10/19:10; bounded source collection, no replay of expired windows. BLS ICS daily, max 60 events, truncation/failure visible; six fixed PR metadata daily, partial/blocked state, no credentials. Audit/hourly report actual source projection; no HQ POST. No full market verdict/stock quote or real LS proof. Sequential collection can temporarily block HTTPS; measure latency.

## 6. Railway isolated service (A1 and cost gate only)
Project quantrade 638b8687-7dd7-41d5-85ba-fafdbc89bd8c, verification 7716d6d3-1e0c-4d5d-aee5-e13fd5022a39. Six existing services, no volume, no pending patch observed; recheck before mutation. Create one empty isolated stage-a-office service; no old service repoint. Use Railway connector staging and exact pinned commitSha (repo ringoincidents/quantrade, branch integration/quantrade-1.0-20261129), NOT branch-following source. Config only new service: repo root, Dockerfile verification/private-office/Dockerfile.ui-auth, one replica, serverless sleep, proposed 0.128 GB/0.25 vCPU if supported, restart NEVER, no volume, healthcheck /health (process only), CDN off. Generate Railway HTTPS domain for port 8080 on new service; if empty service/domain staging unavailable, stop/review, do not launch unconfigured image. Only approved A1 can apply isolated pending patch; no unrelated pending changes.
Variables (new service only, via trusted admin/secret UI; do not send to assistant):
~~~text
OFFICE_ORIGIN=https://<generated-domain>.up.railway.app
OFFICE_ACCESS_TOKEN=<tls-admin/office-access.key contents>
QT_MANUAL_PORTFOLIO_ENABLED=0
QT_STAGE_A_PULL_ENABLED=1
QT_STAGE_A_ENV=PUBLIC_REFERENCE
QT_STAGE_A_SOURCE_URL=https://<approved-public-ip>:<approved-port>
QT_STAGE_A_SOURCE_CA=<ca.crt PEM>
QT_STAGE_A_CLIENT_CERT=<client.crt PEM>
QT_STAGE_A_CLIENT_KEY=<client.key PEM>
QT_STAGE_A_PULL_REQUEST_KEY=<pull-request.key contents, no newline>
QT_STAGE_A_PULL_RECEIPT_KEY=<pull-receipt.key contents, no newline>
~~~
Unset QT_STAGE_A_RECEIVER_ENABLED (not literal 0), OFFICE_BROKER_LINK_KEY, QT_MANUAL_PORTFOLIO_DB, QT_PRIVATE_STORAGE_ACCEPTED, QT_TREASURY_ARCHIVE_DIR, QT_BLS_REFERENCE_DB, QT_FX_REFERENCE_DB, QT_PUBLIC_OFFICE_PROJECTION_FILE. Do not attach provider/AI/account secrets. Never transfer CA private key or server private key. Railway temporary files only for loading client TLS material; canonical state on Vultr. Railway browser sessions reset on restart; re-login expected. Source stores signed first receipt per exact payload digest; repeated pull of same digest idempotent, nonce replay/expired/mismatched ACK rejected. This is transport acknowledgement, not human consumption.

## 7. Bounded actual server trial (A1)
After security/budget gates and approved configuration, start only candidate. Original 30-minute elapsed window includes any restarts.
~~~sh
systemctl start qt-stage-a-runtime.service
systemctl status qt-stage-a-runtime.service --no-pager
journalctl -u qt-stage-a-runtime.service -n 25 --no-pager
systemctl show qt-stage-a-runtime.service -p MemoryCurrent -p MemoryPeak -p CPUUsageNSec -p TasksCurrent -p Result
free -m; df -h /srv
systemctl is-active qt-public-duty.timer qt-operations-audit.timer qt-audit-hq-prepare.timer squid.service
~~~
After exact new Railway deployment, open generated HTTPS domain; login using separate owner token. Verify unauthorized redirect/wrong origin, Field/Lab/Office, source observation timestamps, audit and hourly report, BLS calendar status, research PR status, 5m scaled synthetic portfolio and no private data, manual/account/API paths 503. No source success implied by UI health. Select trial window spanning scheduled collection; NOT_RUN outside windows is not success. Validate actual mTLS/host, signed receipt, restart/duplicate, no unauthorized data. Capture old workload latency and resource before/after, source p95 target <=1s warm read, report cold start and collection unavailability separately; stop if actual costs or old workload regress. 
Read-only signed receipt proof on new candidate only, after UI pull:
~~~sh
sudo -u qt-verify env PYTHONPATH="$CHECKOUT/verification/private-office:$CHECKOUT/verification/operations-duty" /usr/bin/python3 -B - "$ROOT" <<'PY'
import json,sqlite3,sys
from pathlib import Path
from command_contract import read_key
from stage_a_transport import verify
p=Path(sys.argv[1]); key=read_key(p/"pull-receipt.key")
db=sqlite3.connect((p/"pull.sqlite").as_uri()+"?mode=ro",uri=True)
assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
rows=db.execute("SELECT sha,first_received,nonce,receipt FROM receipts ORDER BY first_received").fetchall()
for sha,at,nonce,body in rows:
    v=verify(json.loads(body),key)
    assert v["projection_sha"]==sha and v["recorded_at"]==at and v["nonce"]==nonce
print("SIGNED_RECEIPTS",len(rows),"LATEST_SHA",rows[-1][0] if rows else None)
db.close()
PY
~~~
Within A1, stop/restart only new Vultr runtime and new Railway Office once. Repeat proof: prior receipt persists; same digest does not increase count, newer digest may. Re-login after Railway restart, source state restored. If certificate/receipt/database/latency/resource/cost fails, stop. End original A1 window: stop new runtime and new Railway deployment, close new port per approved rule, retain evidence.

## 8. Sustained limited pilot (A2 separate approval)
Require A1 documented PASS: actual public source collection, UI, real mTLS, restart durable receipt, auth, capacity, latency, no cost excess. If insufficient headroom or firewall, HOLD. After separate A2 approval max 7 days, while candidate stopped, root:
~~~sh
install -d -m 0755 /etc/systemd/system/qt-stage-a-runtime.service.d
test ! -e /etc/systemd/system/qt-stage-a-runtime.service.d/90-approved-pilot.conf
printf '[Service]\nRuntimeMaxSec=7d\n' > /etc/systemd/system/qt-stage-a-runtime.service.d/90-approved-pilot.conf
systemd-analyze verify /etc/systemd/system/qt-stage-a-runtime.service
systemctl daemon-reload
systemctl start qt-stage-a-runtime.service
~~~
Recheck A0 volatile health and approved firewall before start. Start only new exact pinned Railway service. No automatic boot enable. Record 24h/72h/7d actual source, audit, receipt, missed jobs, load and cost. Stop at 7d or earlier gate failure. Final 18/18 operating acceptance is separate. Access URL from Railway -> quantrade -> verification -> stage-a-office -> Settings -> Networking -> Public Networking; open /workspace?space=field, lab, office. No actual new URL yet.

## 9. Stop / rollback
Stop on resource cap, existing service degradation, stale/integrity/TLS/auth failure, p95 regression, budget risk or expiration:
~~~sh
systemctl stop qt-stage-a-runtime.service
systemctl is-active qt-public-duty.timer qt-operations-audit.timer qt-audit-hq-prepare.timer squid.service
~~~
Stop only stage-a-office via Railway, confirm old six services unchanged, remove only exact approved new firewall rule, preserve all candidate evidence. No delete/overwrite old DB. When stopped, copy candidate DBs/archives to new root-only backup path; check SQLite integrity; restore only to distinct new path under separate approval. Remove only new A2 override after review; no auto revert to old checkout. Key rotation/revocation separate. No actual deploy/host changes performed.

## 10. Independent HQ continuation (not part of A1/A2)
11:00 KST 2026-11-29 digest dffbb023ac56a43bc97be027d9c9045a722d5316f166f25759dd6ac88f9ca7c7, attempted 11:46:56, comment null, 13 #150 comments had no matching digest. UNKNOWN stays. Historical read-only reconcile with original report and verified publisher; no forced SENT or POST. New approve-continuation requires expired report, validated source, recorded approval ref and environment gate; adds a separate event bound to old hour/attempt, leaves UNKNOWN and audit finding open, permits only later hours. First test on verified copy, then separately approve any actual operational DB application and exchange. Example ON SEPARATE COPY only after HQ-specific approval:
~~~sh
QT_HQ_CONTINUATION_ENABLED=1 /usr/bin/python3 -B "$CHECKOUT/verification/operations-duty/hq_bridge.py" --db "$APPROVED_COPY_DB" approve-continuation --digest dffbb023ac56a43bc97be027d9c9045a722d5316f166f25759dd6ac88f9ca7c7 --approval-ref "$HQ_APPROVAL_REF"
~~~
No replay of expired report. Newly unknown delivery blocks later reports until separately reconciled or explicitly approved continuation. Approval reference points to external human decision, not cryptographic proof of authority. No actual operational change, no retry, no recovered delivery claim.
