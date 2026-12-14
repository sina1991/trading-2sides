#!/usr/bin/env bash
# Provision unused portable slots from installed executables, without account state.
set -euo pipefail
[[ $EUID == 0 ]]
exec 8>/run/lock/twosides-headless.lock
flock -n 8
prefix=/var/lib/twosides-demo/.wine11/drive_c
for phase in 2 3; do
    for role in Prop Personal; do
        source=$prefix/$role/terminal64.exe
        destination=$prefix/Phase$phase$role
        [[ -s $source && ! -L $source ]]
        if [[ -e $destination ]]; then
            [[ -f $destination/.twosides-portable-slot && -s $destination/terminal64.exe ]] ||
                { echo "Existing unmanaged slot: Phase$phase$role"; exit 1; }
            echo "Existing slot: Phase$phase$role"
            continue
        fi
        install -d -m700 -o twosides-demo -g twosides-demo "$destination"
        install -m700 -o twosides-demo -g twosides-demo "$source" "$destination/terminal64.exe"
        install -m600 -o twosides-demo -g twosides-demo /dev/null "$destination/.twosides-portable-slot"
        echo "Prepared: Phase$phase$role"
    done
done
echo "No terminal launched. Register independent accounts in each phase."
