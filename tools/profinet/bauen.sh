#!/usr/bin/env bash
# Baut das Profinet-Testgeraet "pn_rebel" im Container. Aendert nichts an der laufenden Simulation.
#
#   sudo bash /opt/rebel-sim/tools/profinet/bauen.sh
#
# Laedt p-net v0.2.0 (rt-labs, GPLv3, letzte vollstaendige offene Fassung) und OSAL (BSD) von GitHub in festen
# Staenden; beide kommen nicht ins eigene Repository. Ergebnis: $ZIEL/bin/pn_rebel.
# Mit ECHTZEIT=1 laufen die Threads mit Echtzeitprioritaet (nur, wenn der Proxmox-Host das dem Container erlaubt).
set -euo pipefail
HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ZIEL="${ZIEL:-/opt/rebel-sim-profinet}"
ECHTZEIT="${ECHTZEIT:-0}"
MELDUNGEN="${MELDUNGEN:-WARNING}"   # Meldungen des Stacks: DEBUG, INFO, WARNING, ERROR
PNET_STAND=3e650720850e1f31f8a419c8aa135a2e81b44ddb   # v0.2.0
OSAL_STAND=88784fcfff7a1b74e20bdeb71a55c2cdd22b4a59   # von p-net v0.2.0 verlangt

for p in git gcc ip python3; do command -v "$p" >/dev/null || { echo "Es fehlt: $p"; exit 1; }; done

holen() {  # Adresse, Stand, Ordner
  if [ ! -d "$3/.git" ]; then git init -q "$3"; git -C "$3" remote add origin "$1"; fi
  if [ "$(git -C "$3" rev-parse -q --verify HEAD 2>/dev/null || true)" != "$2" ]; then
    git -C "$3" fetch -q --depth 1 origin "$2"
    git -C "$3" -c advice.detachedHead=false checkout -q --force "$2"
  fi
}
mkdir -p "$ZIEL/quellen" "$ZIEL/bin"
echo "Quellen holen ..."
holen https://github.com/rtlabs-com/p-net.git "$PNET_STAND" "$ZIEL/quellen/p-net"
holen https://github.com/rtlabs-com/osal.git "$OSAL_STAND" "$ZIEL/quellen/osal"
PN="$ZIEL/quellen/p-net"; OS="$ZIEL/quellen/osal"; BAU="$ZIEL/bau"
rm -rf "$BAU"; mkdir -p "$BAU/include" "$BAU/app"

# Einstellungen: Vorgabewerte aus CMakeLists.txt einsetzen (statt cmake)
python3 - "$PN" "$BAU/include" "$MELDUNGEN" <<'PY'
import re, sys
pn, ziel, meldungen = sys.argv[1:4]
cm = open(pn + "/CMakeLists.txt").read()
werte = {k: v for k, v in re.findall(r'set\s*\((\w+)\s+(\S+)\s+CACHE', cm)}
schalter = dict(re.findall(r'option\s*\((\w+)\s+"[^"]*"\s+(ON|OFF)\)', cm))
werte["LOG_LEVEL"] = meldungen
for name in ("options.h", "pnet_options.h"):
    t = open("%s/%s.in" % (pn, name)).read()
    t = re.sub(r'#cmakedefine01 (\w+)', lambda m: "#define %s %d" % (m[1], schalter[m[1]] == "ON"), t)
    t = re.sub(r'@(\w+)@', lambda m: werte[m[1]], t)
    open("%s/%s" % (ziel, name), "w").write(t)
open(ziel + "/pnet_version.h", "w").write(
    '#ifndef PNET_VERSION_H\n#define PNET_VERSION_H\n#define PNET_VERSION_MAJOR 0\n#define PNET_VERSION_MINOR 2\n'
    '#define PNET_VERSION_PATCH 0\n#define PNET_VERSION "0.2.0"\n#endif\n')
open(ziel + "/pnet_export.h", "w").write('#ifndef PNET_EXPORT_H\n#define PNET_EXPORT_H\n#define PNET_EXPORT\n#endif\n')
PY

# Ablaufsteuerung von p-net uebernehmen, eigene Teile dazu. Prozessdaten alle 4 ms statt alle 100 ms.
for f in sampleapp_common.c sampleapp_common.h app_utils.c app_utils.h app_log.c app_log.h app_data.h; do
  cp "$PN/sample_app/$f" "$BAU/app/"
done
cp "$HIER"/geraet/*.c "$HIER"/geraet/*.h "$BAU/app/"
sed -i -E 's/(#define APP_TICKS_UPDATE_DATA +)100/\14/' "$BAU/app/sampleapp_common.h"
grep -qE 'APP_TICKS_UPDATE_DATA +4$' "$BAU/app/sampleapp_common.h"
# Diese Meldung kaeme bei SPS in STOP mit jedem Datenaustausch (250 je Sekunde)
sed -i '/Setting outputs to default values/d' "$BAU/app/sampleapp_common.c"

# Virtuelle Netzwerkkarten melden 10000 Mbit/s; das kennt p-net nicht und bricht den Verbindungsaufbau ab
# ("no local Ethernet port with high enough speed"). Die Testkarte gilt deshalb immer als 100 Mbit/s vollduplex.
sed 's/calculate_mau_type (port_type, speed, eth_status_linux.duplex)/calculate_mau_type (PORT_TP, SPEED_100, DUPLEX_FULL)/' \
  "$PN/src/ports/linux/pnal.c" > "$BAU/app/pnal.c"
grep -q 'calculate_mau_type (PORT_TP, SPEED_100, DUPLEX_FULL)' "$BAU/app/pnal.c"

FLAGS=(-std=gnu99 -O2 -g -Wall -Wno-unused-parameter -Wno-unused-but-set-variable -Wno-array-bounds -ffunction-sections -fdata-sections)
if [ "$ECHTZEIT" = 1 ]; then FLAGS+=(-DUSE_SCHED_FIFO); fi
EIN=(-I"$BAU/include" -I"$BAU/app" -I"$PN/include" -I"$PN/src" -I"$PN/src/common" -I"$PN/src/device"
     -I"$PN/src/ports/linux" -I"$OS/include" -I"$OS/src/linux")
QUELLEN=()
for f in "$PN"/src/device/*.c "$PN"/src/common/*.c; do
  [ "$(basename "$f")" = pf_snmp.c ] || QUELLEN+=("$f")
done
for f in pnal_eth pnal_udp pnal_filetools; do QUELLEN+=("$PN/src/ports/linux/$f.c"); done
QUELLEN+=("$OS/src/linux/osal.c" "$OS/src/linux/osal_log.c" "$BAU"/app/*.c)
echo "Bauen (${#QUELLEN[@]} Dateien) ..."
gcc "${FLAGS[@]}" "${EIN[@]}" "${QUELLEN[@]}" -Wl,--gc-sections -lpthread -lrt -o "$ZIEL/bin/pn_rebel"
install -m 755 "$HIER/geraet/set_network_parameters" "$ZIEL/bin/set_network_parameters"
echo "Fertig: $ZIEL/bin/pn_rebel (Echtzeitprioritaet: $ECHTZEIT)"
