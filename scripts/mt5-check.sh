#!/usr/bin/env bash
set -eu
. /etc/os-release
echo "$PRETTY_NAME / $(uname -m) / CPUs: $(nproc)"
free -h
df -h /opt
systemctl is-active trading-2sides || true
ss -lnt '( sport = :5905 or sport = :8791 )'
for x in wine Xvfb x11vnc; do command -v "$x" || echo "$x missing"; done
