#!/usr/bin/env bash
# Install the reviewed reference-only local SOP cycle from a detached exact SHA.
# This does NOT activate investment authority or change existing seven timers.
set -euo pipefail
umask 077
sha="${1:-}"
mode="${2:-}"
[[ "$mode" = "" || "$mode" = "--with-read-extensions" ]] || { echo "MODE_INVALID"; exit 2; }
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "PIN_REQUIRED"; exit 2; }
[[ "$(id -u)" = 0 ]] || { echo "ROOT_REQUIRED"; exit 2; }
release="/opt/quantrade-sop/$sha"
[[ "$(git -C "$release" rev-parse HEAD)" = "$sha" ]]
[[ -z "$(git -C "$release" status --porcelain --untracked-files=all)" ]]
[[ "$(realpath "$release")" = "$release" ]]
[[ "$(stat -c %u "$release")" = 0 ]]
python=/opt/qt-broker-read/venv/bin/python
[[ -x "$python" ]]
export PYTHONPATH="$release:$release/verification/private-office:$release/research/market_data_vault:$release/research/qt_mri"
export PYTHONDONTWRITEBYTECODE=1
"$python" -B -c 'import broker_archive as a; from quantrade.institutional import sop_schedule as s; a.check(); s.load_baseline(); print("QT_SOP_HOST_PREFLIGHT_PASS")'
"$python" -B -m unittest discover -s "$release/verification/private-office" -p test_sop_local_cycle.py
"$python" -B -m unittest discover -s "$release/tests/institutional" -p test_sop_schedule.py
"$python" -B -m unittest discover -s "$release/verification/private-office" -p test_broker_reader.py
bash -n "$release/verification/private-office/install_sop_local.sh"
available=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
[[ "$available" -ge 307200 ]] || { echo "MEMORY_HEADROOM_BLOCKED"; exit 2; }
for unit in qt-broker-read.timer qt-daily-pull.timer qt-portfolio-review.timer qt-daily-work.timer; do
    systemctl is-active --quiet "$unit" || { echo "EXISTING_TIMER_INACTIVE $unit"; exit 2; }
done
service=/etc/systemd/system/qt-sop-local.service
timer=/etc/systemd/system/qt-sop-local.timer
for p in "$service" "$timer"; do
    [[ ! -e "$p" && ! -L "$p" ]] || { echo "EXISTING_UNIT_REVIEW_REQUIRED"; exit 2; }
done
dropdir=/etc/systemd/system/qt-broker-read.service.d
drop="$dropdir/50-qt-reviewed-read-extensions.conf"
if [[ "$mode" = "--with-read-extensions" ]]; then
    [[ "$(systemctl show qt-broker-read.service -p FragmentPath --value)" = /etc/systemd/system/qt-broker-read.service ]]
    [[ -z "$(systemctl show qt-broker-read.service -p DropInPaths --value)" ]]
    [[ ! -e "$drop" && ! -L "$drop" && ! -L "$dropdir" ]]
    [[ "$(systemctl show qt-broker-read.service -p ExecStart --value)" = *"/opt/qt-broker-read/broker_archive.py --run"* ]]
    ! systemctl is-active --quiet qt-broker-read.service
fi
tmp=$(mktemp -d)
installed=0
extension=0
success=0
cleanup() {
    rc=$?
    trap - EXIT
    if [[ "$success" = 0 ]]; then
        if [[ "$extension" = 1 ]]; then rm -f "$drop"; fi
        if [[ "$installed" = 1 ]]; then
            systemctl disable --now qt-sop-local.timer >/dev/null 2>&1 || true
            rm -f "$service" "$timer"
        fi
        systemctl daemon-reload || true
    fi
    rm -rf "$tmp"
    exit "$rc"
}
trap cleanup EXIT
cat > "$tmp/qt-sop-local.service" <<EOF
[Unit]
Description=QuanTrade local SOP reference analysis and work registry
After=qt-broker-read.service qt-daily-pull.service qt-portfolio-review.service qt-daily-work.service
ConditionPathIsMountPoint=/mnt/qt-chart-lab
[Service]
Type=oneshot
User=root
UMask=0077
Environment=PYTHONPATH=$PYTHONPATH
Environment=PYTHONDONTWRITEBYTECODE=1
NoNewPrivileges=true
ProtectSystem=full
ProtectHome=true
PrivateTmp=true
PrivateNetwork=true
MemoryMax=128M
CPUQuota=20%
TasksMax=16
TimeoutStartSec=60
ExecStart=$python -B $release/verification/private-office/sop_local_cycle.py
EOF
cat > "$tmp/qt-sop-local.timer" <<'EOF'
[Unit]
Description=QuanTrade approved SOP five-minute reference checks
[Timer]
OnCalendar=*-*-* *:00/5:00 UTC
AccuracySec=15s
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemd-analyze verify "$tmp/qt-sop-local.service" "$tmp/qt-sop-local.timer"
installed=1
install -m 0644 "$tmp/qt-sop-local.service" "$service"
install -m 0644 "$tmp/qt-sop-local.timer" "$timer"
systemctl daemon-reload
# A successful oneshot may be unloaded before systemctl show returns.
# Require a fresh run receipt as well as successful start and mount gate.
started=$(date +%s)
if ! systemctl start qt-sop-local.service || ! journalctl -u qt-sop-local.service --since "@$started" --no-pager -o cat | grep -q '^QT_SOP_LOCAL_CYCLE {'; then
    systemctl disable --now qt-sop-local.timer || true
    rm -f "$service" "$timer"
    systemctl daemon-reload
    echo "QT_SOP_INSTALL_BLOCKED_EXISTING_TIMERS_UNCHANGED"
    exit 2
fi
systemctl enable --now qt-sop-local.timer
systemctl is-active --quiet qt-sop-local.timer
journalctl -u qt-sop-local.service -n 6 --no-pager
if [[ "$mode" = "--with-read-extensions" ]]; then
    mkdir -p "$dropdir"
    cat > "$tmp/read-extensions.conf" <<EOF
[Service]
Environment=PYTHONPATH=$PYTHONPATH
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=QT_HELD_CANDLES_ENABLED=1
Environment=QT_ORDER_READ_ENABLED=1
ExecStart=
ExecStart=$python -B $release/verification/private-office/broker_archive.py --run
EOF
    extension=1
    install -m 0644 "$tmp/read-extensions.conf" "$drop"
    systemctl daemon-reload
    [[ "$(systemctl show qt-broker-read.service -p ExecStart --value)" = *"$release/verification/private-office/broker_archive.py --run"* ]]
    systemctl is-active --quiet qt-broker-read.timer
    echo "QT_READ_EXTENSIONS_CONFIGURED NEXT_EXISTING_BROKER_TIMER"
fi
success=1
echo "QT_SOP_REFERENCE_INSTALL_PASS"
