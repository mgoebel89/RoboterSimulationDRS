#!/bin/bash
# Erzeugt das Vorschaubild einer Welt fuer die Weltenliste (Linux/Container).
#
#   vorschau.sh rebel_tisch.wbt      -> worlds/rebel_tisch.jpg
#
# Webots startet kurz mit Bild (ohne --no-rendering), der Controller speichert
# die Ansicht aus dem Viewpoint der Welt und beendet Webots wieder.
#
# Das Bild hat die Groesse der 3D-Ansicht. Ohne Fenstermanager (Xvfb) nimmt Webots das Fenster aus seinen
# Einstellungen, und die Simulationsplaetze merken sich dort 640x480 - davon blieb fuer die 3D-Ansicht neben
# Szenenbaum, Konsole und Editor nur ein Streifen von etwa 100 Pixeln. Darum hier eigene Einstellungen
# (Kopie mit grossem Fenster) und --fullscreen: nur die 3D-Ansicht, etwa 1280x780.
set -euo pipefail
WELT="${1:?Welt fehlt, z.B. rebel_tisch.wbt}"
BASIS="$(cd "$(dirname "$0")/.." && pwd)"
BILD="$BASIS/worlds/${WELT%.wbt}.jpg"
[ -f "$BASIS/worlds/$WELT" ] || { echo "Welt nicht gefunden: $WELT"; exit 1; }
BREITE=1280 HOEHE=960

ARBEIT="$(mktemp -d)"
trap 'rm -rf "$ARBEIT"' EXIT
mkdir -p "$ARBEIT/config/Cyberbotics" "$ARBEIT/log"
EIGENE="${XDG_CONFIG_HOME:-$HOME/.config}/Cyberbotics"
KOPIERT=0
for f in "$EIGENE"/Webots-*.conf; do   # Grafik-Einstellungen uebernehmen, nur das Fenster aendern
  [ -f "$f" ] || continue
  sed -e "s/^maximized=.*/maximized=false/" -e "s/^size=@Size(.*/size=@Size($BREITE $HOEHE)/" \
    "$f" > "$ARBEIT/config/Cyberbotics/$(basename "$f")"
  KOPIERT=1
done
if [ "$KOPIERT" = 0 ]; then
  printf '[Internal]\nfirstLaunch=false\n\n[MainWindow]\nmaximized=false\nsize=@Size(%s %s)\n' "$BREITE" "$HOEHE" \
    > "$ARBEIT/config/Cyberbotics/Webots-R2025a.conf"
fi

# Webots merkt sich je Welt die Fensteraufteilung (worlds/.<welt>.wbproj, mit Editor und Konsole); die
# ueberstimmt --fullscreen. Ohne sichtbares Fenster (Simulationsplaetze) ist sie bedeutungslos -> weg damit.
rm -f "$BASIS/worlds/.${WELT%.wbt}.wbproj"

# erst in eine eigene Datei: misslingt das Bild, bleibt das alte stehen und es gibt eine Fehlermeldung
NEU="$ARBEIT/vorschau.jpg"
export XDG_CONFIG_HOME="$ARBEIT/config" VORSCHAU_BILD="$NEU" IRC_HOST=127.0.0.1 IRC_PORTS=1 LOG_DIR="$ARBEIT/log"
timeout 120 xvfb-run --auto-servernum -s "-screen 0 ${BREITE}x${HOEHE}x24" \
  webots --batch --fullscreen --mode=realtime --stdout --stderr "$BASIS/worlds/$WELT" >/dev/null 2>&1 || true
[ -s "$NEU" ] || { echo "Kein Bild entstanden"; exit 1; }
cp -f "$NEU" "$BILD"
echo "Vorschaubild: $BILD"
