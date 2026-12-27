"""Rueckweg Roboter -> SPS klaeren: Welche Signale aus iRC kommen ueber die App-Schnittstelle im Container an?

Beim Schultest am 27.10.2026 kam ein in iRC eingeschaltetes globales Signal (GSig 11) nicht im Container an. Damals
wurde nur GetRobotState und dort nur "state" angesehen. Dieses Skript beobachtet gleichzeitig beide Abfragewege
(GetRobotState und GetRobotStateStream) und beide Felder (state und target_state) fuer GSig, DOut und DIn.

Es liest nur: Es schaltet nichts und bewegt nichts. Die Lehrkraft schaltet die Signale in iRC.

  /opt/rebel-sim-probe/bin/python3 tools/gsig_rueckweg.py --ziel <IP des PCs mit iRC> [--bericht datei.json]

Voraussetzung: iRC laeuft, die App "WebotsSim" ist installiert und eingeschaltet. iRC zeigt Nummer = Schnittstelle + 1.
"""

import argparse
import queue
import sys
import threading
import time

ARTEN = (("GSigs", "GSig"), ("DOuts", "DOut"), ("DIns", "DIn"))
WEGE = ("Abfrage", "Strom")

SCHRITTE = (
    ("GSig von Hand", "GSig", "In iRC GSig 11 von Hand EIN- und nach 2 s wieder AUSSCHALTEN (Ein-/Ausgaenge)."),
    ("GSig im Programm", "GSig", "In iRC ein kleines Programm laufen lassen: Digitaler Ausgang, Kanaltyp GSig, Kanal 12, "
                                 "an - Warten 2 s - aus."),
    ("DOut von Hand", "DOut", "In iRC den Ausgang DOut 11 EIN- und nach 2 s wieder AUSSCHALTEN (Ersatzweg)."),
)


def signale(zustand):
    """RobotState (als dict) -> {(Art, Nummer wie in iRC, Feld): an?}. Fehlende Felder sind 0 bzw. LOW."""
    raus = {}
    for liste, art in ARTEN:
        for e in zustand.get(liste, []):
            for feld in ("state", "target_state"):
                if feld == "target_state" and art == "DIn":
                    continue
                raus[(art, int(e.get("id", 0)) + 1, feld)] = e.get(feld) == "HIGH"
    return raus


def aenderungen(alt, neu):
    """Unterschiede zweier Signalbilder -> [(Art, Nummer, Feld, an?)]; neu gemeldete Signale zaehlen, wenn sie an sind."""
    return [(a, n, f, an) for (a, n, f), an in sorted(neu.items()) if an != alt.get((a, n, f), False)]


class Beobachter:
    """Verfolgt beide Wege in eigenen Faeden und legt jede Aenderung in die Warteschlange."""

    def __init__(self, abfrage, strom, takt=0.05):
        self.abfrage, self.strom, self.takt = abfrage, strom, takt
        self.neu, self.fehler, self.anzahl = queue.Queue(), {}, dict.fromkeys(WEGE, 0)
        self.stopp = threading.Event()

    def _verfolgen(self, weg, bilder):
        alt = None
        try:
            for z in bilder:
                self.anzahl[weg] += 1
                bild = signale(z)
                if alt is not None:
                    for a in aenderungen(alt, bild):
                        self.neu.put((time.time(), weg) + a)
                alt = bild
                if self.stopp.is_set():
                    return
        except Exception as e:   # noqa: BLE001  (gRPC-Fehler sollen im Bericht stehen, nicht den Test beenden)
            if not self.stopp.is_set():
                self.fehler[weg] = str(getattr(e, "details", lambda: e)())

    def _abfragen(self):
        while not self.stopp.is_set():
            yield self.abfrage()
            time.sleep(self.takt)

    def starten(self):
        for weg, bilder in (("Abfrage", self._abfragen()), ("Strom", self.strom())):
            threading.Thread(target=self._verfolgen, args=(weg, bilder), daemon=True).start()

    def sammeln(self, zeit, genug=None, ausgabe=print):
        """Aenderungen fuer hoechstens zeit Sekunden sammeln; genug(liste) beendet vorzeitig."""
        liste, ende = [], time.monotonic() + zeit
        while time.monotonic() < ende and not (genug and genug(liste)):
            try:
                a = self.neu.get(timeout=0.2)
            except queue.Empty:
                continue
            liste.append(a)
            ausgabe("  %s  %-7s %s %d %-12s %s" % (time.strftime("%H:%M:%S", time.localtime(a[0])), a[1], a[2], a[3],
                                                  a[4], "AN" if a[5] else "aus"))
        return liste

    def leeren(self):
        while not self.neu.empty():
            self.neu.get_nowait()


def wege(liste, art):
    """Auf welchen Wegen kam ein Signal dieser Art an? -> ["Abfrage/state", ...]"""
    return sorted({"%s/%s" % (w, f) for _, w, a, _, f, an in liste if a == art and an})


def ablauf(b, beobachter, eingabe=input, ausgabe=print, zeit=30):
    beobachter.starten()
    ergebnis = {}
    for name, art, anleitung in SCHRITTE:
        ausgabe("\n%s\nErst Enter druecken, dann schalten. Ich beobachte %d s." % (anleitung, zeit))
        if eingabe("Enter = los, u = ueberspringen: ").strip().lower() == "u":
            b.info(name, "uebersprungen")
            continue
        beobachter.leeren()

        def fertig(liste, art=art):   # alle Wege, die das Einschalten gemeldet haben, melden auch das Ausschalten
            an = {(w, n, f) for _, w, a, n, f, x in liste if a == art and x}
            aus = {(w, n, f) for _, w, a, n, f, x in liste if a == art and not x}
            return bool(an) and an <= aus and time.time() - liste[-1][0] > 1.0
        liste = beobachter.sammeln(zeit, fertig, ausgabe)
        gefunden = wege(liste, art)
        ergebnis[name] = gefunden
        nummern = sorted({n for _, _, a, n, _, an in liste if a == art and an})
        daten = [{"weg": w, "signal": "%s %d" % (a, n), "feld": f, "an": an} for _, w, a, n, f, an in liste]
        if gefunden:
            b.ok(name, "%s %s kommt an ueber: %s" % (art, nummern, ", ".join(gefunden)), daten)
        else:
            b.warnung(name, "kein %s angekommen" % art, daten or None)
    beobachter.stopp.set()
    for weg in WEGE:
        if weg in beobachter.fehler:
            b.fehler("Weg " + weg, beobachter.fehler[weg])
        elif not beobachter.anzahl[weg]:
            b.warnung("Weg " + weg, "keine Zustaende empfangen")
        else:
            b.info("Weg " + weg, "%d Zustaende empfangen" % beobachter.anzahl[weg])
    if ergebnis.get("GSig von Hand") or ergebnis.get("GSig im Programm"):
        b.info("Folgerung", "Rueckweg ueber GSig moeglich")
    elif ergebnis.get("DOut von Hand"):
        b.info("Folgerung", "GSig kommt nicht an, DOut schon: Rueckweg ueber DOut bauen")
    else:
        b.warnung("Folgerung", "Kein Signal angekommen: App WebotsSim in iRC eingeschaltet? Richtiger PC?")
    return ergebnis


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ziel", required=True, help="IP des PCs mit iRC (oder des ReBeL)")
    p.add_argument("--port", type=int, default=5000)
    p.add_argument("--zeit", type=int, default=30, help="Beobachtungszeit je Schritt in Sekunden")
    p.add_argument("--bericht", help="Ergebnis als JSON ablegen")
    a = p.parse_args()

    import probetest_sps
    b = probetest_sps.Bericht("Rueckweg iRC -> Container, %s" % a.ziel)
    try:
        app = probetest_sps.App(a.ziel, a.port, "WebotsSim", 5)
        app.bereit()
        info = probetest_sps._als_dict(app.aufruf("GetSystemInfo"))
    except Exception as e:   # noqa: BLE001
        b.fehler("App-Schnittstelle", "%s (laeuft iRC, ist die App WebotsSim eingeschaltet?)"
                 % (str(getattr(e, "details", lambda: e)()) or "keine Antwort"))
        b.schreiben(a.bericht)
        return 1
    b.ok("App-Schnittstelle", "iRC %s" % info.get("version", "?"))

    def strom():
        _, rein, raus = app._methode("GetRobotStateStream")
        f = app.kanal.unary_stream("/robotcontrolapp.RobotControlApp/GetRobotStateStream",
                                   request_serializer=lambda x: x.SerializeToString(), response_deserializer=raus.FromString)
        for z in f(rein(app_name="WebotsSim")):
            yield probetest_sps._als_dict(z)

    ablauf(b, Beobachter(lambda: probetest_sps._als_dict(app.aufruf("GetRobotState")), strom), input, print, a.zeit)
    b.schreiben(a.bericht)
    return 0


if __name__ == "__main__":
    sys.exit(main())
