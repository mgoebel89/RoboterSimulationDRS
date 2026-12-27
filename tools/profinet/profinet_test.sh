#!/usr/bin/env bash
# Machbarkeitstest Profinet: virtuelles Profinet-Geraet im Container starten, beobachten, messen.
#
#   sudo bash /opt/rebel-sim/tools/profinet/profinet_test.sh <Befehl>
#
#   selbsttest [s]   Geraet gegen eine nachgebildete Steuerung pruefen (abgeschlossenes Netz, beruehrt eth0 nicht)
#   netz <IP>        Kommt die Testkarte ins Netz? (IP = Router oder SPS)
#   suchen           Profinet-Teilnehmer im Netz auflisten
#   start [name]     Geraet starten (Vorgabename rebel-sim)
#   status           Zustand und letzte Meldungen
#   messen [s]       Takt und Aussetzer messen, waehrend die SPS verbunden ist (Vorgabe 60 s)
#   stop             Geraet beenden und die Testkarte entfernen
#   vergessen        gespeicherten Namen und IP loeschen (bei gestopptem Geraet)
#
# Das Geraet bekommt eine eigene Netzwerkkarte (macvlan) in einem eigenen Netzbereich, denn die SPS vergibt ihm
# Name und IP-Adresse. Die Adresse des Containers bleibt unberuehrt. Nach einem Neustart des Containers ist alles weg.
set -euo pipefail
HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="${ZIEL:-/opt/rebel-sim-profinet}/bin"
NETZ=rebelpn; KARTE=pn0; DIENST=rebel-profinet-test
DATEN=/var/lib/rebel-sim/profinet; LAUF=/run/rebel-profinet

[ "$(id -u)" = 0 ] || { echo "Bitte als root starten."; exit 1; }

gebaut() { [ -x "$BIN/pn_rebel" ] || { echo "Erst bauen: sudo bash $HIER/bauen.sh"; exit 1; }; }

netz_da() { [ -e "/run/netns/$NETZ" ]; }

testkarte() {  # eigener Netzbereich mit eigener Karte am selben Netz wie eth0; feste MAC aus der von eth0
  if netz_da; then return; fi
  local ober mac
  ober="$(ip -o route show default | awk '{print $5; exit}')"
  mac="06:$(cut -d: -f2-6 "/sys/class/net/$ober/address")"
  ip netns add "$NETZ"
  # Eine eben entfernte Testkarte haelt ihre MAC noch kurz besetzt, deshalb mehrere Versuche
  local v fertig=""
  for v in 1 2 3 4 5 6 7 8 9 10; do
    if ip link add link "$ober" name "$KARTE" netns "$NETZ" address "$mac" type macvlan mode bridge 2>/dev/null &&
       ip -n "$NETZ" link set lo up 2>/dev/null && ip -n "$NETZ" link set "$KARTE" up 2>/dev/null; then
      fertig=1; break
    fi
    ip -n "$NETZ" link del "$KARTE" 2>/dev/null || true
    sleep 0.5
  done
  if [ -z "$fertig" ]; then ip netns del "$NETZ"; echo "Testkarte laesst sich nicht anlegen."; exit 1; fi
  sleep 1
}
laeuft() { systemctl is-active -q "$DIENST"; }
aufraeumen() { if ! laeuft && netz_da; then ip netns del "$NETZ"; fi; }
werkzeug() { ip netns exec "$NETZ" python3 "$HIER/pn_werkzeug.py" --karte "$KARTE" "$@"; }

case "${1:-}" in
  netz)
    [ -n "${2:-}" ] || { echo "Welche IP soll antworten? z.B. netz 192.168.2.1"; exit 1; }
    testkarte; trap aufraeumen EXIT; werkzeug netz "$2" ;;
  suchen)
    testkarte; trap aufraeumen EXIT; werkzeug suchen ;;
  start)
    gebaut
    if laeuft; then echo "Laeuft schon (status zeigt den Zustand)."; exit 0; fi
    systemctl reset-failed "$DIENST" 2>/dev/null || true
    testkarte; mkdir -p "$DATEN" "$LAUF"; rm -f "$LAUF/status.json"
    systemd-run -q --unit="$DIENST" --description="Profinet-Testgeraet ReBeL-Simulation" \
      -p Nice=-10 ip netns exec "$NETZ" "$BIN/pn_rebel" -i "$KARTE" -s "${2:-rebel-sim}" -p "$DATEN" -j "$LAUF/status.json"
    sleep 2
    if ! laeuft; then journalctl -u "$DIENST" -n 20 --no-pager -o cat; aufraeumen; exit 1; fi
    echo "Geraet laeuft. In PLCnext Engineer nach Profinet-Geraeten suchen und den Namen zuweisen." ;;
  status)
    if ! laeuft; then echo "Geraet laeuft nicht."; exit 1; fi
    cat "$LAUF/status.json"; ip -n "$NETZ" -br addr show "$KARTE"
    journalctl -u "$DIENST" --no-pager -o short-precise | grep -E 'BEREIT|VERBUNDEN|GETRENNT|DATEN|BLINKEN|IP-Adresse|FEHLER|Error (class|code)|Warning' | tail -n 25 || true ;;
  messen)
    laeuft || { echo "Geraet laeuft nicht (start)."; exit 1; }
    e=0; werkzeug --json "$LAUF/messung.json" messen "${2:-60}" || e=$?
    cat "$LAUF/status.json"; echo "Ergebnis: $LAUF/messung.json"; exit "$e" ;;
  stop)
    systemctl stop "$DIENST" 2>/dev/null || true
    aufraeumen; echo "Geraet beendet, Testkarte entfernt." ;;
  vergessen)
    if laeuft; then echo "Erst stop."; exit 1; fi
    rm -rf "$DATEN"; echo "Name und IP-Adresse geloescht." ;;
  selbsttest)
    gebaut
    A=rebelpn-a; B=rebelpn-b; TMP="$(mktemp -d)"; PID=""
    ende() {
      if [ -n "$PID" ]; then kill "$PID" 2>/dev/null || true; wait "$PID" 2>/dev/null || true; fi
      ip netns del "$A" 2>/dev/null || true; ip netns del "$B" 2>/dev/null || true; rm -rf "$TMP"
    }
    trap ende EXIT
    ip netns add "$A"; ip netns add "$B"
    ip link add pnta netns "$A" type veth peer name pntb netns "$B"
    ip -n "$A" link set lo up; ip -n "$A" link set pnta up
    ip -n "$B" link set lo up; ip -n "$B" link set pntb up; ip -n "$B" addr add 10.99.0.1/24 dev pntb
    mkdir "$TMP/daten"
    ip netns exec "$A" "$BIN/pn_rebel" -i pnta -s rebel-sim -p "$TMP/daten" -j "$TMP/status.json" >"$TMP/geraet.log" 2>&1 &
    PID=$!
    sleep 2
    e=0
    ip netns exec "$B" python3 "$HIER/pn_pruefsteuerung.py" --karte pntb --ip 10.99.0.1 --geraet-ip 10.99.0.2 \
      --dauer "${2:-20}" || e=$?
    sleep 1; cat "$TMP/status.json" 2>/dev/null || true
    if [ "$e" != 0 ]; then echo "--- Meldungen des Geraets"; tail -n 60 "$TMP/geraet.log"; fi
    exit "$e" ;;
  *) sed -n '2,17p' "$0"; exit 1 ;;
esac
