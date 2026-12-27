"""Kleine Profinet-Steuerung zum Pruefen des Testgeraets, wenn keine echte SPS da ist.

Spielt den Verbindungsaufbau einer SPS nach (DCP: Name und IP vergeben; Connect, PrmEnd, ApplicationReady) und
tauscht dann zyklisch 2 Byte je Richtung aus. Geprueft wird: Geraet meldet sich, nimmt Name/IP an, Verbindung
kommt zustande, Spiegelbyte folgt der Steuerung, Lebenszaehler laeuft, sauberes Trennen und Wiederverbinden.

Nur fuer den Selbsttest in einem abgeschlossenen virtuellen Netz (profinet_test.sh selbsttest), nicht im Schulnetz:
das Programm vergibt Namen und IP-Adressen. Ersetzt den Test mit der AXCF 2152 nicht.
"""

import argparse
import os
import select
import socket
import struct
import sys
import threading
import time

from pn_werkzeug import ETH_PN, auswerten, dcp_suchen, ethertyp, karte_oeffnen

RPC_PORT = 34964
HERSTELLER, GERAET = 0x0493, 0x0002
MODUL, SUBMODUL = 0x50, 0x150
UUID_REST = bytes.fromhex("6c9711d18271")
IFACE_GERAET = bytes.fromhex("0100a0de976cd111827100a02442df7d")
OBJEKT_LE = bytes.fromhex("0000a0de976cd1118271") + struct.pack("!HHH", 1, GERAET, HERSTELLER)
GUT = 0x80
EIN_KENNUNG = 0x8001               # Telegrammkennung Geraet -> Steuerung (vergibt die Steuerung)
DATEN = 40                          # Mindestlaenge der zyklischen Nutzdaten
#           Steckplatz, Untersteckplatz des Kopfmoduls (DAP)
DAP = [(0, 0x0001, 0x0001), (0, 0x8000, 0x8000), (0, 0x8001, 0x8001)]


def block(typ, inhalt):
    return struct.pack("!HHBB", typ, len(inhalt) + 2, 1, 0) + inhalt


class Fehler(Exception):
    pass


class Pruefsteuerung:
    def __init__(self, karte, eigene_ip, untersetzung=8):
        self.karte, self.ip, self.untersetzung = karte, eigene_ip, untersetzung
        self.takt = 0.001 * untersetzung
        self.raw, self.mac = karte_oeffnen(karte, ETH_PN)
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp.bind((eigene_ip, RPC_PORT))
        self.sitzung = 0
        self.laeuft = False
        self.frist = 600            # Ueberwachung des Anlaufs in 100 ms (CMInitiatorActivityTimeoutFactor)
        self.aus = [0, 0]
        self.ein, self.ein_gueltig, self.empfangen = [0, 0], False, []

    # --- DCP ---

    def dcp_setzen(self, ziel_mac, opt, sub, wert):
        inhalt = struct.pack("!H", 0) + wert                       # BlockQualifier 0: nur voruebergehend
        bl = struct.pack("!BBH", opt, sub, len(inhalt)) + inhalt + b"\0" * (len(inhalt) % 2)
        xid = int.from_bytes(os.urandom(4), "big")
        self.raw.send((ziel_mac + self.mac + struct.pack("!HHBBIHH", ETH_PN, 0xFEFD, 4, 0, xid, 0, len(bl)) + bl)
                      .ljust(60, b"\0"))
        ende = time.monotonic() + 5
        while time.monotonic() < ende:
            if select.select([self.raw], [], [], 0.2)[0]:
                typ, d = ethertyp(self.raw.recv(2048))
                if typ == ETH_PN and d[:4] == b"\xfe\xfd\x04\x01" and struct.unpack("!I", d[4:8])[0] == xid:
                    if d[12:14] == b"\x05\x04" and d[18]:
                        raise Fehler("DCP Set abgelehnt (Option %d/%d, Fehler %d)" % (opt, sub, d[18]))
                    return
        raise Fehler("keine Antwort auf DCP Set (Option %d/%d)" % (opt, sub))

    # --- RPC ---

    def rpc(self, opnum, bloecke, max_antwort=4132):
        self.folge += 1             # eine Vorgangskennung je Verbindung, Aufrufe zaehlen hoch (wie eine SPS)
        rumpf = struct.pack("<5I", max_antwort, len(bloecke), max_antwort, 0, len(bloecke)) + bloecke
        kopf = (bytes([4, 0, 0x28, 0, 0x10, 0, 0, 0]) + OBJEKT_LE + IFACE_GERAET + self.vorgang
                + struct.pack("<IIIHHHHHBB", 0, 1, self.folge, opnum, 0xFFFF, 0xFFFF, len(rumpf), 0, 0, 0))
        self.udp.sendto(kopf + rumpf, (self.geraet_ip, RPC_PORT))
        ende = time.monotonic() + 5
        while time.monotonic() < ende:
            if not select.select([self.udp], [], [], 0.2)[0]:
                continue
            d, wer = self.udp.recvfrom(4096)
            # Antwort in der Bytefolge des Geraets; der hintere Teil der Kennung ist davon unabhaengig
            if d[1] == 2 and d[48:56] == self.vorgang[8:]:
                reihe = "<" if d[4] & 0x10 else ">"
                if struct.unpack(reihe + "I", d[64:68])[0] != self.folge:
                    continue
                status, laenge = struct.unpack(reihe + "II", d[80:88])
                if status:
                    raise Fehler("Geraet lehnt ab: PNIO-Status 0x%08X" % status)
                return d[100:100 + laenge]
            if d[1] == 0:
                self.anfrage_beantworten(d, wer)
        raise Fehler("keine RPC-Antwort (Aufruf %d)" % opnum)

    def anfrage_beantworten(self, d, wer):
        """Anfrage des Geraets (ApplicationReady) bestaetigen."""
        reihe = "<" if d[4] & 0x10 else ">"
        anfang = 100
        typ = struct.unpack("!H", d[anfang:anfang + 2])[0]
        if typ != 0x0112:
            raise Fehler("unerwartete Anfrage des Geraets: Block 0x%04X" % typ)
        bl = block(0x8112, bytes(2) + self.ar + struct.pack("!HHHH", self.schluessel, 0, 8, 0))
        rumpf = struct.pack(reihe + "5I", 0, len(bl), len(bl), 0, len(bl)) + bl
        kopf = bytearray(d[:80])
        kopf[1], kopf[2] = 2, 0x0A
        kopf[74:76] = struct.pack(reihe + "H", len(rumpf))
        self.udp.sendto(bytes(kopf) + rumpf, wer)
        self.bereit = True

    # --- Verbindung ---

    def verbinden(self, geraet_mac, geraet_ip):
        self.geraet_mac, self.geraet_ip = geraet_mac, geraet_ip
        self.sitzung += 1
        self.schluessel, self.ar, self.bereit = self.sitzung, os.urandom(16), False
        self.vorgang, self.folge = os.urandom(16), 0
        name = b"pruefsteuerung"
        initiator = bytes.fromhex("dea00000") + UUID_REST + struct.pack("!HHH", 1, 1, 0xFFFF)
        ar = block(0x0101, struct.pack("!H", 1) + self.ar + struct.pack("!H", self.schluessel) + self.mac + initiator
                   + struct.pack("!IHHH", 0x40000011, self.frist, ETH_PN, len(name)) + name)

        def iocr(typ, kennung, daten, staende):
            # RT-Klasse 2 im Feld IOCRProperties: so verlangt es die Norm beim Anlauf "Advanced"
            t = struct.pack("!HHHIHHHHHHIHHH6sHI", typ, typ, ETH_PN, 2, DATEN, kennung, 32, self.untersetzung, 1, 0,
                            0xFFFFFFFF, 3, 3, 0xC000, bytes(6), 1, 0)
            for liste in (daten, staende):
                t += struct.pack("!H", len(liste)) + b"".join(struct.pack("!HHH", *x) for x in liste)
            return block(0x0102, t)

        dap = [(s, u) for s, u, _ in DAP]
        # Vom Geraet: DAP-Zustaende 0..2, Daten 3..4 + Zustand 5, Empfangszustand der Ausgaenge 6
        ein = iocr(1, EIN_KENNUNG, [(s, u, i) for i, (s, u) in enumerate(dap)] + [(1, 1, 3)], [(1, 1, 6)])
        # Zum Geraet: Daten 0..1 + Zustand 2, Empfangszustaende 3..6
        aus = iocr(2, 0xFFFF, [(1, 1, 0)], [(s, u, 3 + i) for i, (s, u) in enumerate(dap)] + [(1, 1, 6)])
        erwartet = struct.pack("!HIHIHH", 1, 0, 0, 1, 0, len(DAP)) + b"".join(
            struct.pack("!HIHHHBB", u, kennung, 0, 1, 0, 1, 1) for _, u, kennung in DAP)
        kopplung = struct.pack("!HIHIHH", 1, 0, 1, MODUL, 0, 1) + struct.pack("!HIH", 1, SUBMODUL, 3) \
            + struct.pack("!HHBB", 1, 2, 1, 1) + struct.pack("!HHBB", 2, 2, 1, 1)
        alarm = block(0x0103, struct.pack("!HHIHHHHHH", 1, ETH_PN, 0, 1, 3, 1, 200, 0xC000, 0xA000))
        antwort = self.rpc(0, ar + ein + aus + block(0x0104, erwartet) + block(0x0104, kopplung) + alarm)

        self.aus_kennung = None
        i = 0
        while i + 4 <= len(antwort):
            typ, laenge = struct.unpack("!HH", antwort[i:i + 4])
            inhalt = antwort[i + 6:i + 4 + laenge]
            if typ == 0x8102 and inhalt[:2] == b"\0\2":
                self.aus_kennung = struct.unpack("!H", inhalt[4:6])[0]
            if typ == 0x8104:
                raise Fehler("Geraet meldet abweichende Module (ModuleDiffBlock): %s" % inhalt.hex())
            i += 4 + laenge
        if self.aus_kennung is None:
            raise Fehler("keine Telegrammkennung fuer die Ausgaenge erhalten")

        self.ein_gueltig, self.empfangen, self.laeuft = False, [], True
        self.faeden = [threading.Thread(target=f, daemon=True) for f in (self.senden, self.empfangen_schleife)]
        for f in self.faeden:
            f.start()
        self.rpc(4, block(0x0110, bytes(2) + self.ar + struct.pack("!HHHH", self.schluessel, 0, 1, 0)))
        ende = time.monotonic() + 10
        while not self.bereit:
            if time.monotonic() > ende:
                raise Fehler("Geraet meldet nicht ApplicationReady")
            if select.select([self.udp], [], [], 0.2)[0]:
                d, wer = self.udp.recvfrom(4096)
                if d[1] == 0:
                    self.anfrage_beantworten(d, wer)

    def senden(self):
        zaehler, naechste = 0, time.monotonic()
        while self.laeuft:
            zaehler = (zaehler + 32 * self.untersetzung) & 0xFFFF
            nutz = bytes(self.aus) + bytes([GUT] * 5)
            self.raw.send(self.geraet_mac + self.mac + struct.pack("!HHHH", 0x8100, 0xC000, ETH_PN, self.aus_kennung)
                          + nutz.ljust(DATEN, b"\0") + struct.pack("!HBB", zaehler, 0x35, 0))
            naechste += self.takt
            time.sleep(max(0, naechste - time.monotonic()))

    def empfangen_schleife(self):
        while self.laeuft:
            if not select.select([self.raw], [], [], 0.2)[0]:
                continue
            typ, d = ethertyp(self.raw.recv(2048))
            if typ == ETH_PN and d[:2] == struct.pack("!H", EIN_KENNUNG) and len(d) >= DATEN + 6:
                self.empfangen.append(time.monotonic_ns())
                self.ein = [d[2 + 3], d[2 + 4]]
                self.ein_gueltig = d[2 + 5] == GUT and d[2 + 6] == GUT and bool(d[2 + DATEN + 2] & 0x04)

    def trennen(self):
        self.rpc(1, block(0x0114, bytes(2) + self.ar + struct.pack("!HHHH", self.schluessel, 0, 4, 0)))
        self.abbrechen()

    def abbrechen(self):
        """Ohne Abmeldung aufhoeren (wie gezogenes Netzwerkkabel)."""
        self.laeuft = False
        for f in self.faeden:
            f.join()

    def warten(self, bedingung, zeit, was):
        ende = time.monotonic() + zeit
        while time.monotonic() < ende:
            if bedingung():
                return
            time.sleep(0.005)
        raise Fehler(was)


def selbsttest(karte, eigene_ip, geraet_ip, dauer):
    st = Pruefsteuerung(karte, eigene_ip)

    def ok(text):
        print("[ OK ] " + text)

    geraete = dcp_suchen(karte, 3)
    if len(geraete) != 1:
        raise Fehler("genau 1 Geraet erwartet, gefunden: %s" % geraete)
    g = geraete[0]
    mac = bytes.fromhex(g["mac"].replace(":", ""))
    if g["kennung"] != "%04x/%04x" % (HERSTELLER, GERAET):
        raise Fehler("falsche Geraetekennung %s" % g["kennung"])
    ok("Geraet meldet sich: Name \"%s\", Kennung %s" % (g["name"], g["kennung"]))

    st.dcp_setzen(mac, 2, 2, b"rebel-sim-pruef")
    st.dcp_setzen(mac, 1, 2, socket.inet_aton(geraet_ip) + socket.inet_aton("255.255.255.0") + bytes(4))
    time.sleep(1)
    g = dcp_suchen(karte, 3)[0]
    if (g["name"], g["ip"]) != ("rebel-sim-pruef", geraet_ip):
        raise Fehler("Name/IP nicht uebernommen: %s" % g)
    ok("Name und IP-Adresse werden uebernommen (%s, %s)" % (g["name"], g["ip"]))

    st.verbinden(mac, geraet_ip)
    st.warten(lambda: st.ein_gueltig, 5, "keine gueltigen Daten vom Geraet")
    ok("Verbindung aufgebaut, Takt %d ms, Daten gueltig" % (st.takt * 1000))

    zeiten = []
    for wert in [0x01, 0x80, 0xA5, 0x5A, 0xFF, 0x00] * 5:
        st.aus = [wert, wert ^ 0xFF]
        t = time.monotonic()
        st.warten(lambda: st.ein[0] == wert, 2, "Spiegelbyte folgt nicht (0x%02X)" % wert)
        zeiten.append((time.monotonic() - t) * 1000)
    ok("Spiegelbyte stimmt bei %d Mustern, hin und zurueck im Mittel %.0f ms, hoechstens %.0f ms"
       % (len(zeiten), sum(zeiten) / len(zeiten), max(zeiten)))

    vorher = st.ein[1]
    st.warten(lambda: st.ein[1] != vorher, 2, "Lebenszaehler steht")
    ok("Lebenszaehler laeuft")

    st.empfangen = []
    print("       Dauerlauf %g s ..." % dauer)
    time.sleep(dauer)
    if not st.ein_gueltig or time.monotonic_ns() - st.empfangen[-1] > 1e9:
        raise Fehler("Verbindung im Dauerlauf verloren")
    w = auswerten(st.empfangen)
    ok("Dauerlauf: %(telegramme)d Telegramme, Takt %(takt_ms).2f ms, 99,9 %% unter %(p999_ms).2f ms, "
       "max %(max_ms).2f ms, ueber 3 Takte: %(laenger_als_3_takte)d" % w)

    st.trennen()
    ok("Abmelden")
    time.sleep(1)
    st.aus = [0x3C, 0]
    st.verbinden(mac, geraet_ip)
    st.warten(lambda: st.ein_gueltig and st.ein[0] == 0x3C, 5, "nach Neuverbindung keine Daten")
    ok("Neu verbunden")
    time.sleep(1)                   # Anlauf abschliessen lassen: hier geht es um den Abbruch im Betrieb
    st.abbrechen()
    time.sleep(1)
    st.verbinden(mac, geraet_ip)
    st.warten(lambda: st.ein_gueltig and st.ein[0] == 0x3C, 5, "nach Abbruch keine Neuverbindung")
    ok("Nach hartem Abbruch (wie gezogenes Kabel) wieder verbunden")
    st.trennen()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--karte", required=True)
    p.add_argument("--ip", required=True, help="eigene Adresse der Pruefsteuerung")
    p.add_argument("--geraet-ip", required=True)
    p.add_argument("--dauer", type=float, default=20)
    a = p.parse_args()
    try:
        selbsttest(a.karte, a.ip, a.geraet_ip, a.dauer)
    except Fehler as e:
        print("[FEHL] %s" % e)
        return 1
    print("Selbsttest bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
