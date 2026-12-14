#!/usr/bin/env bash
set -euo pipefail
[[ $EUID == 0 ]] || { echo "Run using sudo"; exit 1; }
cd "$(dirname "$0")"
exec 9>/run/lock/30na-login-install.lock
flock 9
exec python3 -I -B register_login.py
