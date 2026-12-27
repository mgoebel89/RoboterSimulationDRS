"""Werkzeuge fuer den Profinet-Machbarkeitstest (ohne Zusatzpakete, als root im Netzbereich des Testgeraets).

  netz    ARP-Anfrage an eine bekannte Adresse mit der MAC der Testkarte: laesst das Netz fremde MACs durch?
  suchen  DCP-Rundruf: Welche Profinet-Teilnehmer sieht der Container? (aendert nichts)
  messen  Abstaende der zyklischen Telegramme in beide Richtungen (Takt, Schwankung, Aussetzer)

Aufruf ueber tools/profinet/profinet_test.sh (netz | suchen | messen).
"""

import argparse
import json
import select
import socket
import struct
import sys
import time

ETH_PN, ETH_VLAN, ETH_ARP, ETH_ALLE = 0x8892, 0x8100, 0x0806, 0x0003
DCP_RUF = bytes.fromhex("010ecf000000")
AUSGEHEND = 4                       # sockaddr_ll.sll_pkttype PACKET_OUTGOING
SO_TIMESTAMPNS = 35


def mac_text(b):
    return ":".join("%02x" % x for x in b)


def karte_oeffnen(karte, typ=ETH_ALLE):
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(typ))
    s.bind((karte, typ))
    return s, s.getsockname()[4]


def ethertyp(rahmen):
    """(Typ, Nutzdaten) ohne einen eventuell vorhandenen VLAN-/Prioritaetskopf."""
    typ, ab = struct.unpack("!H", rahmen[12:14])[0], 14
    if typ == ETH_VLAN and len(rahmen) >= 18:
        typ, ab = struct.unpack("!H", rahmen[16:18])[0], 18
    return typ, rahmen[ab:]


# --- netz ---

def arp_probe(karte, ziel, zeit=3.0):
    """ARP-Probe (Absender 0.0.0.0, belegt keine Adresse). Rueckgabe: MAC des Ziels oder None."""
    s, mac = karte_oeffnen(karte)
    paket = (b"\xff" * 6 + mac + struct.pack("!HHHBBH", ETH_ARP, 1, 0x0800, 6, 4, 1)
             + mac + bytes(4) + bytes(6) + socket.inet_aton(ziel)).ljust(60, b"\0")
    ende, naechste = time.monotonic() + zeit, 0
    while time.monotonic() < ende:
        if time.monotonic() >= naechste:
            s.send(paket)
            naechste = time.monotonic() + 0.5
        if select.select([s], [], [], 0.1)[0]:
            typ, d = ethertyp(s.recv(2048))
            if typ == ETH_ARP and d[6:8] == b"\0\2" and d[14:18] == socket.inet_aton(ziel):
                return mac_text(d[8:14])
    return None


# --- DCP ---

def dcp_bloecke(daten):
    """DCP-Bloecke -> [(Option, Unteroption, Inhalt)]"""
    raus, i = [], 0
    while i + 4 <= len(daten):
        opt, sub, laenge = struct.unpack("!BBH", daten[i:i + 4])
        raus.append((opt, sub, daten[i + 4:i + 4 + laenge]))
        i += 4 + laenge + laenge % 2
    return raus


def dcp_antwort_lesen(nutz):
    """Identify-Antwort -> dict oder None"""
    if len(nutz) < 12 or nutz[:2] != b"\xfe\xff" or nutz[2] != 5 or nutz[3] != 1:
        return None
    laenge = struct.unpack("!H", nutz[10:12])[0]
    g = {"name": "", "hersteller": "", "ip": "", "kennung": "", "rolle": ""}
    for opt, sub, inhalt in dcp_bloecke(nutz[12:12 + laenge]):
        wert = inhalt[2:]           # die ersten 2 Byte sind BlockInfo
        if (opt, sub) == (2, 1):
            g["hersteller"] = wert.decode("latin-1").strip("\0 ")
        elif (opt, sub) == (2, 2):
            g["name"] = wert.decode("latin-1").strip("\0 ")
        elif (opt, sub) == (2, 3) and len(wert) >= 4:
            g["kennung"] = "%02x%02x/%02x%02x" % tuple(wert[:4])
        elif (opt, sub) == (2, 4) and wert:
            g["rolle"] = "+".join(n for b, n in ((1, "Geraet"), (2, "Steuerung"), (4, "Multidevice"), (8, "Diagnose"))
                                  if wert[0] & b)
        elif (opt, sub) == (1, 2) and len(wert) >= 12:
            g["ip"] = socket.inet_ntoa(wert[:4])
            g["maske"] = socket.inet_ntoa(wert[4:8])
    return g


def dcp_suchen(karte, zeit=3.0):
    """Identify-All an alle Profinet-Teilnehmer. Rueckgabe: Liste von dicts."""
    s, mac = karte_oeffnen(karte)
    ruf = (DCP_RUF + mac + struct.pack("!HHBBIHH", ETH_PN, 0xFEFE, 5, 0, 0x5EBE1001, 1, 4)
           + b"\xff\xff\x00\x00").ljust(60, b"\0")
    gefunden, ende, naechste = {}, time.monotonic() + zeit, 0
    while time.monotonic() < ende:
        if time.monotonic() >= naechste:
            s.send(ruf)
            naechste = time.monotonic() + 1.0
        if select.select([s], [], [], 0.1)[0]:
            rahmen = s.recv(2048)
            typ, nutz = ethertyp(rahmen)
            g = dcp_antwort_lesen(nutz) if typ == ETH_PN else None
            if g:
                g["mac"] = mac_text(rahmen[6:12])
                gefunden[g["mac"]] = g
    return sorted(gefunden.values(), key=lambda g: g["name"])


# --- messen ---

def auswerten(zeiten_ns):
    """Zeitstempel (ns) -> Kennwerte der Abstaende in ms. Aussetzer: laenger als 3 Takte (uebliche Ueberwachung)."""
    ab = sorted((b - a) / 1e6 for a, b in zip(zeiten_ns, zeiten_ns[1:]))
    if not ab:
        return None
    takt = ab[len(ab) // 2]
    return {"telegramme": len(zeiten_ns), "takt_ms": round(takt, 3), "min_ms": round(ab[0], 3),
            "p99_ms": round(ab[min(len(ab) - 1, int(len(ab) * 0.99))], 3),
            "p999_ms": round(ab[min(len(ab) - 1, int(len(ab) * 0.999))], 3), "max_ms": round(ab[-1], 3),
            "laenger_als_2_takte": sum(a > 2 * takt for a in ab),
            "laenger_als_3_takte": sum(a > 3 * takt for a in ab)}


def messen(karte, dauer):
    s, _ = karte_oeffnen(karte)
    s.setsockopt(socket.SOL_SOCKET, SO_TIMESTAMPNS, 1)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
    stroeme, ende = {}, time.monotonic() + dauer
    while time.monotonic() < ende:
        if not select.select([s], [], [], 0.2)[0]:
            continue
        rahmen, zusatz, _, absender = s.recvmsg(2048, 256)
        typ, nutz = ethertyp(rahmen)
        if typ != ETH_PN or len(nutz) < 6:
            continue
        kennung = struct.unpack("!H", nutz[:2])[0]
        if not 0x8000 <= kennung <= 0xFBFF:      # nur zyklische Daten (RT-Klasse 1)
            continue
        zeit = time.time_ns()
        for ebene, art, wert in zusatz:
            if ebene == socket.SOL_SOCKET and art == SO_TIMESTAMPNS:
                sek, ns = struct.unpack("qq", wert[:16])
                zeit = sek * 10**9 + ns
        richtung = "Geraet -> SPS" if absender[2] == AUSGEHEND else "SPS -> Geraet"
        stroeme.setdefault((richtung, kennung), []).append(zeit)
    return [dict(auswerten(z), richtung=r, telegrammkennung="0x%04X" % k)
            for (r, k), z in sorted(stroeme.items()) if len(z) > 1]


def bewertung(stroeme):
    """Klartext-Urteil zum Machbarkeitstest."""
    if len({s["richtung"] for s in stroeme}) < 2:
        return "KEIN DATENAUSTAUSCH: es fehlen Telegramme in mindestens einer Richtung"
    if any(s["laenger_als_3_takte"] for s in stroeme):
        return "NICHT STABIL: Pausen laenger als 3 Takte, die SPS wuerde bei dieser Taktzeit abbrechen"
    if any(s["laenger_als_2_takte"] for s in stroeme):
        return "KNAPP: einzelne Pausen laenger als 2 Takte, Taktzeit eine Stufe groesser waehlen"
    return "STABIL: keine Pause laenger als 2 Takte"


def main(argumente=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--karte", default="pn0")
    p.add_argument("--json", help="Ergebnis zusaetzlich in diese Datei schreiben")
    u = p.add_subparsers(dest="was", required=True)
    n = u.add_parser("netz")
    n.add_argument("ziel", help="IP, die sicher antwortet (Router oder SPS)")
    u.add_parser("suchen")
    m = u.add_parser("messen")
    m.add_argument("dauer", type=float, nargs="?", default=60)
    a = p.parse_args(argumente)

    if a.was == "netz":
        mac = arp_probe(a.karte, a.ziel)
        ergebnis = {"ziel": a.ziel, "mac": mac}
        print("[ OK ] %s antwortet der Testkarte (MAC %s)" % (a.ziel, mac) if mac else
              "[FEHL] %s antwortet der Testkarte nicht. Laeuft das Ziel? Sonst Proxmox: Firewall-Haken an der "
              "Netzwerkkarte des Containers entfernen (MAC-Filter)." % a.ziel)
        gut = bool(mac)
    elif a.was == "suchen":
        ergebnis = dcp_suchen(a.karte)
        for g in ergebnis:
            print("%-24s %-16s %s  %-22s %-12s %s" % (g["name"] or "(ohne Name)", g["ip"] or "-", g["mac"],
                                                      g["rolle"] or "-", g["kennung"], g["hersteller"]))
        print("%d Profinet-Teilnehmer gefunden" % len(ergebnis))
        gut = bool(ergebnis)
    else:
        print("Messe %g s ..." % a.dauer)
        stroeme = messen(a.karte, a.dauer)
        ergebnis = {"dauer_s": a.dauer, "stroeme": stroeme, "urteil": bewertung(stroeme)}
        for s in stroeme:
            print("%s (%s): %d Telegramme, Takt %.2f ms, min %.2f, 99 %% unter %.2f, 99,9 %% unter %.2f, max %.2f ms, "
                  "ueber 2/3 Takte: %d/%d" % (s["richtung"], s["telegrammkennung"], s["telegramme"], s["takt_ms"],
                                             s["min_ms"], s["p99_ms"], s["p999_ms"], s["max_ms"],
                                             s["laenger_als_2_takte"], s["laenger_als_3_takte"]))
        print(ergebnis["urteil"])
        gut = ergebnis["urteil"].startswith("STABIL")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(ergebnis, f, ensure_ascii=False, indent=2)
    return 0 if gut else 1


if __name__ == "__main__":
    sys.exit(main())
