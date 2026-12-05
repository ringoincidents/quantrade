#!/usr/bin/env bash
# Local-only migration of Chart Lab. No public listener or firewall changes.
set -Eeuo pipefail
umask 077
old=/opt/quantrade-chart-lab
new=/opt/quantrade-chart-lab-v06
mount=/mnt/qt-chart-lab
owner="$mount/owner"
unit=qt-chart-lab-backend.service
dropdir=/etc/systemd/system/$unit.d
drop="$dropdir/60-v06.conf"
oldsha=cb5ee2e50c670928af9d657f9dbb37680c81b175
newsha=afcc744cec0d1599c1e32baad7539df7bad65507
test "$(id -u)" = 0
test "$(git -C "$old" rev-parse HEAD)" = "$oldsha"
test -z "$(git -C "$old" status --porcelain)"
test "$(findmnt -rn -M "$mount" -o SOURCE,FSTYPE)" = "/dev/mapper/qt-chart-lab ext4"
test "$(stat -c '%a %U' "$owner")" = "700 qt-chart-lab"
test "$(stat -c '%a %U' "$owner/chart-lab-v03.sqlite")" = "600 qt-chart-lab"
test ! -e "$new" && test ! -L "$new"
test ! -e "$owner/chart-lab-v06.sqlite" && test ! -L "$owner/chart-lab-v06.sqlite"
test ! -e "$drop" && test ! -L "$drop"
test -z "$(systemctl show "$unit" -p DropInPaths --value)"
if systemctl is-active --quiet qt-chart-lab-trial-close.timer; then echo "TRIAL_STILL_ACTIVE"; exit 1; fi
systemctl is-active --quiet "$unit"
test "$(ss -H -lnt 'sport = :18443' | awk '{print $4}')" = '127.0.0.1:18443'
if ufw status | grep -q '18443'; then echo "TRIAL_RULE_PRESENT"; exit 1; fi
test "$(awk '/MemAvailable:/{print int($2/1024)}' /proc/meminfo)" -ge 300
test "$(df -B1 --output=avail "$mount" | tail -1)" -ge 134217728
uuid=$(cryptsetup luksUUID /var/lib/qt-chart-lab/storage.luks | tr -d '-')
pp="$new:$new/verification/private-office:$new/verification/operations-duty:$new/research/market_data_vault:$new/research/qt_mri"
(umask 022; git init --quiet "$new"; GIT_TERMINAL_PROMPT=0 git -C "$new" fetch --depth 1 https://github.com/ringoincidents/quantrade.git "$newsha"; git -C "$new" checkout --detach FETCH_HEAD)
test "$(git -C "$new" rev-parse HEAD)" = "$newsha"
test -z "$(git -C "$new" status --porcelain)"
runuser -u qt-chart-lab -- env PYTHONPATH="$pp" python3 -B -c 'import chart_lab_office,chart_lab_remote,study_catalog; assert len(study_catalog.CATALOG)==10'
archive="$owner/chart-lab-v03-backup-$(date -u +%Y%m%dT%H%M%SZ).sqlite"
changed=0
success=0
rollback() {
  rc=$?
  trap - EXIT
  if [ "$success" -ne 1 ]; then
    set +e
    systemctl stop "$unit"
    if [ "$changed" -eq 1 ]; then rm -f -- "$drop"; fi
    systemctl daemon-reload
    systemctl start "$unit"
    if systemctl is-active --quiet "$unit"; then echo "V06_NOT_ACTIVATED; LEGACY_SERVICE_ACTIVE; COPIES_RETAINED"; else echo "V06_NOT_ACTIVATED; LEGACY_RESTART_FAILED"; fi
    exit "$((rc==0?1:rc))"
  fi
}
trap rollback EXIT
systemctl stop "$unit"
runuser -u qt-chart-lab -- env PYTHONPATH="$pp" QT_PRIVATE_STORAGE_ACCEPTED=1 QT_PRIVATE_LUKS_MOUNT="$mount" QT_PRIVATE_LUKS_UUID="$uuid" python3 -B "$new/verification/chart-lab-native/migrate_rehearsal.py" --source "$owner/chart-lab-v03.sqlite" --archive "$archive" --target "$owner/chart-lab-v06.sqlite" --legacy-engine "$old/verification/chart-lab-native/engine.py"
install -d -m 0755 "$dropdir"
changed=1
cat > "$drop" <<EOF
[Service]
WorkingDirectory=$new
Environment=PYTHONPATH=$pp
Environment=QT_CHART_LAB_DB=$owner/chart-lab-v06.sqlite
Environment=QT_CHART_LAB_BIND=127.0.0.1
ExecStart=
ExecStart=/usr/bin/python3 -B $new/verification/private-office/chart_lab_remote.py
ReadOnlyPaths=$new
EOF
chmod 0644 "$drop"
systemctl daemon-reload
systemctl start "$unit"
for i in $(seq 1 20); do
 if ss -H -lnt 'sport = :18443' | grep -q '127.0.0.1:18443'; then break; fi
 sleep .5
done
systemctl is-active --quiet "$unit"
test "$(ss -H -lnt 'sport = :18443' | awk '{print $4}')" = '127.0.0.1:18443'
env PYTHONPATH="$pp" python3 -B - <<'PY'
import sqlite3
from pathlib import Path
from chart_lab_remote import RemoteLab,client_context
p=Path("/mnt/qt-chart-lab/provisioning")
ctx=client_context(str(p/"ca.crt"),str(p/"client.crt"),str(p/"client.key"))
c=RemoteLab("https://127.0.0.1:18443/internal/v1/qt-chart-lab",ctx,(p/"request.key").read_bytes(),(p/"response.key").read_bytes(),Path("/opt/quantrade-chart-lab-v06/verification/chart-lab-native"))
with sqlite3.connect("file:/mnt/qt-chart-lab/owner/chart-lab-v06.sqlite?mode=ro",uri=True) as d:
    sid=d.execute("SELECT id FROM sessions LIMIT 1").fetchone()[0]
r=c.execute("read",{"session":sid})
assert r["editor"]["schema"]=="qt.semantic-drawing.v1"
assert r["study_capability"]["schema"]=="qt.study-spec.v1"
assert r["order_authorized"] is False and r["external_ai_authorized"] is False
assert r["snapshot"]["mode"]=="SYNTHETIC"
print("V06_LOCAL_MTLS_REPLAY_PASS")
PY
success=1
trap - EXIT
echo "V06_LOCAL_BACKEND_PASS; PUBLIC_PORT_NOT_OPENED; OFFSITE_BACKUP_NOT_VERIFIED"
