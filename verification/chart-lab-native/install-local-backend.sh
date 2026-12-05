#!/usr/bin/env bash
# One-shot, local-only activation of the already tested Chart Lab backend.
set -Eeuo pipefail
umask 077
src=/opt/quantrade-chart-lab
mnt=/mnt/qt-chart-lab
db="$mnt/owner/chart-lab-v03.sqlite"
unit=/etc/systemd/system/qt-chart-lab-backend.service
server="$mnt/backend-tls"
provision="$mnt/provisioning"
expected=cb5ee2e50c670928af9d657f9dbb37680c81b175
port=18443
test "$(id -u)" = 0
test "$(git -C "$src" rev-parse HEAD)" = "$expected"
test -z "$(git -C "$src" status --porcelain)"
test "$(findmnt -rn -M "$mnt" -o SOURCE,FSTYPE)" = "/dev/mapper/qt-chart-lab ext4"
test "$(stat -c '%a %U' "$mnt/owner")" = "700 qt-chart-lab"
test "$(stat -c '%a %U' "$db")" = "600 qt-chart-lab"
test ! -e "$unit" && test ! -L "$unit"
test ! -e "$server" && test ! -L "$server"
test ! -e "$provision" && test ! -L "$provision"
test -z "$(ss -H -lnt 'sport = :18443')"
test "$(awk '/MemAvailable:/{print int($2/1024)}' /proc/meminfo)" -ge 300
test "$(df -B1 --output=avail / | tail -1)" -ge 5368709120
uuid=$(cryptsetup luksUUID /var/lib/qt-chart-lab/storage.luks | tr -d '-')
pp="$src:$src/verification/private-office:$src/verification/operations-duty:$src/research/market_data_vault:$src/research/qt_mri"
runuser -u qt-chart-lab -- env PYTHONPATH="$pp" QT_TEST_UUID="$uuid" python3 -B -c 'import os; from storage_layout import EncryptedMountGate; p="/mnt/qt-chart-lab/owner/chart-lab-v03.sqlite"; assert EncryptedMountGate("/mnt/qt-chart-lab",os.environ["QT_TEST_UUID"]).check(p)["private_access"]'
# Keys never leave encrypted storage here. CA and client key remain root-only.
mkdir -m 0700 "$provision"
install -d -m 0700 -o qt-chart-lab -g qt-chart-lab "$server"
cd "$provision"
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 365 -subj '/CN=QT Chart Lab dedicated CA' -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign' -keyout ca.key -out ca.crt > /dev/null 2>&1
candidate=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<NF;i++)if($i=="src"){print $(i+1);exit}}')
public_ip=$(python3 -c 'import ipaddress,sys; a=ipaddress.ip_address(sys.argv[1]); print(a if a.is_global and a.version==4 else "")' "$candidate")
extra=""
if test -n "$public_ip"; then extra=",IP:$public_ip"; fi
printf 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=IP:127.0.0.1%s\n' "$extra" > server.ext
printf 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=clientAuth\n' > client.ext
for role in server client; do
  openssl req -newkey rsa:2048 -nodes -sha256 -subj "/CN=QT Chart Lab $role" -keyout "$role.key" -out "$role.csr" > /dev/null 2>&1
  openssl x509 -req -in "$role.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -days 90 -sha256 -extfile "$role.ext" -out "$role.crt" > /dev/null 2>&1
done
openssl verify -purpose sslserver -CAfile ca.crt server.crt
openssl verify -purpose sslclient -CAfile ca.crt client.crt
for f in ca.crt server.crt server.key; do install -m 0600 -o qt-chart-lab -g qt-chart-lab "$f" "$server/$f"; done
for role in request response; do
  openssl rand -out "$role.key" 32
  install -m 0600 -o qt-chart-lab -g qt-chart-lab "$role.key" "$server/$role.key"
done
# Do not retain the duplicate server private key in provisioning.
rm -- "$provision/server.key"
# No firewall changes, no public listener, no boot enable.
cat > "$unit" <<EOF
[Unit]
Description=QuanTrade Chart Lab synthetic backend (loopback verification)
After=network.target
ConditionPathIsMountPoint=$mnt
[Service]
Type=simple
User=qt-chart-lab
Group=qt-chart-lab
WorkingDirectory=$src
Environment=PYTHONPATH=$pp
Environment=QT_PRIVATE_STORAGE_ACCEPTED=1
Environment=QT_PRIVATE_LUKS_MOUNT=$mnt
Environment=QT_PRIVATE_LUKS_UUID=$uuid
Environment=QT_CHART_LAB_DB=$db
Environment=QT_CHART_LAB_BACKEND_ENABLED=1
Environment=QT_CHART_LAB_BIND=127.0.0.1
Environment=QT_CHART_LAB_PORT=$port
Environment=QT_CHART_LAB_CA_FILE=$server/ca.crt
Environment=QT_CHART_LAB_CERT_FILE=$server/server.crt
Environment=QT_CHART_LAB_TLS_KEY_FILE=$server/server.key
Environment=QT_CHART_LAB_REQUEST_KEY_FILE=$server/request.key
Environment=QT_CHART_LAB_RESPONSE_KEY_FILE=$server/response.key
ExecStart=/usr/bin/python3 -B $src/verification/private-office/chart_lab_remote.py
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$mnt/owner
PrivateTmp=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
MemoryMax=128M
CPUQuota=20%
Restart=no
TimeoutStopSec=15
EOF
chmod 0644 "$unit"
systemd-analyze verify "$unit"
systemctl daemon-reload
trap 'systemctl stop qt-chart-lab-backend.service || true; echo "LOCAL_BACKEND_TEST_FAILED; files retained for diagnosis" >&2' ERR
systemctl start qt-chart-lab-backend.service
for i in $(seq 1 20); do
  if ss -H -lnt 'sport = :18443' | grep -q '127.0.0.1:18443'; then break; fi
  sleep 0.5
done
systemctl is-active --quiet qt-chart-lab-backend.service
env PYTHONPATH="$pp" python3 -B - <<'PY'
import sqlite3
from pathlib import Path
from chart_lab_remote import RemoteLab, client_context, RemoteUnavailable
p=Path("/mnt/qt-chart-lab/provisioning")
ctx=client_context(str(p/"ca.crt"),str(p/"client.crt"),str(p/"client.key"))
c=RemoteLab("https://127.0.0.1:18443/internal/v1/qt-chart-lab",ctx,(p/"request.key").read_bytes(),(p/"response.key").read_bytes(),Path("/opt/quantrade-chart-lab/verification/chart-lab-native"))
with sqlite3.connect("file:/mnt/qt-chart-lab/owner/chart-lab-v03.sqlite?mode=ro",uri=True) as d:
    sid=d.execute("SELECT id FROM sessions LIMIT 1").fetchone()[0]
r=c.execute("read",{"session":sid})
assert len(r["snapshot"]["bars"])==1200 and r["order_authorized"] is False and r["external_ai_authorized"] is False
assert c.execute("route",{"text":"이평선 밀집도 분석"})["route"]=="SKILL"
print("LOCAL_MTLS_STORAGE_PASS")
PY
trap - ERR
printf 'BIND=127.0.0.1:%s; PUBLIC_PORT_NOT_OPENED\n' "$port"
printf 'PUBLIC_IPV4_CANDIDATE=%s\n' "$public_ip"
systemctl show qt-chart-lab-backend.service -p ActiveState -p MainPID -p MemoryCurrent
echo "CHART LAB LOCAL BACKEND PASS"
