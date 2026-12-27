"""Profinet-Machbarkeitstest (Stufe G4): GSDML passt zum Geraet, Auswertung der Taktmessung, DCP-Antworten,
Prueflauf fuer den Rueckweg iRC -> Container. Das Geraet selbst prueft profinet_test.sh selbsttest im Container."""

import os
import re
import sys
import threading
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "tools"), os.path.join(ROOT, "tools", "profinet")]
PN = os.path.join(ROOT, "tools", "profinet")
NS = "{http://www.profibus.com/GSDML/2003/11/DeviceProfile}"

import gsdml_erzeugen  # noqa: E402
import gsig_rueckweg  # noqa: E402
import pn_werkzeug  # noqa: E402

try:
    import google.protobuf  # noqa: E402,F401
    import grpc  # noqa: E402,F401
    MIT_GRPC = True
except ImportError:
    MIT_GRPC = False


def konstanten():
    with open(os.path.join(PN, "geraet", "app_gsdml.h"), encoding="utf-8") as f:
        return {k: int(w, 0) for k, w in re.findall(r"#define (APP_GSDML_\w+)\s+(0x[0-9a-fA-F]+|\d+)\b", f.read())}


class TestGsdml(unittest.TestCase):
    def setUp(self):
        self.k = konstanten()
        self.wurzel = ET.parse(os.path.join(PN, gsdml_erzeugen.DATEI)).getroot()

    def test_datei_ist_aktuell(self):
        with open(os.path.join(PN, gsdml_erzeugen.DATEI), encoding="iso-8859-1") as f:
            self.assertEqual(f.read(), gsdml_erzeugen.gsdml(), "gsdml_erzeugen.py neu laufen lassen")
        self.assertRegex(gsdml_erzeugen.DATEI, r"^GSDML-V2\.4-[^-]+-.+-\d{8}\.xml$")

    def test_kennungen_wie_im_geraet(self):
        ident = self.wurzel.find(".//%sDeviceIdentity" % NS)
        self.assertEqual(int(ident.get("VendorID"), 0), self.k["APP_GSDML_VENDOR_ID"])
        self.assertEqual(int(ident.get("DeviceID"), 0), self.k["APP_GSDML_DEVICE_ID"])
        modul = self.wurzel.find(".//%sModuleItem" % NS)
        self.assertEqual(int(modul.get("ModuleIdentNumber"), 0), self.k["APP_GSDML_MOD_ID_KOPPLUNG"])
        sub = modul.find(".//%sVirtualSubmoduleItem" % NS)
        self.assertEqual(int(sub.get("SubmoduleIdentNumber"), 0), self.k["APP_GSDML_SUBMOD_ID_KOPPLUNG"])
        for richtung, name in (("Input", "APP_GSDML_EIN_BYTES"), ("Output", "APP_GSDML_AUS_BYTES")):
            bytes_ = sub.findall(".//%s%s/%sDataItem" % (NS, richtung, NS))
            self.assertEqual(len(bytes_), self.k[name])
            self.assertTrue(all(b.get("DataType") == "Unsigned8" and len(b) == 8 for b in bytes_))
        dap = self.wurzel.find(".//%sDeviceAccessPointItem" % NS)
        self.assertEqual(int(dap.get("MinDeviceInterval")), self.k["APP_GSDML_MIN_DEVICE_INTERVAL"])

    def test_alle_texte_und_verweise_vorhanden(self):
        texte = [t.get("TextId") for t in self.wurzel.iter(NS + "Text")]
        self.assertEqual(len(texte), len(set(texte)))
        benutzt = {e.get("TextId") for e in self.wurzel.iter() if e.tag != NS + "Text" and e.get("TextId")}
        self.assertEqual(benutzt, set(texte))
        ids = [e.get("ID") for e in self.wurzel.iter() if e.get("ID")]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn(self.wurzel.find(".//%sModuleItemRef" % NS).get("ModuleItemTarget"), ids)


class TestMessung(unittest.TestCase):
    def strom(self, richtung, abstaende_ms):
        t, zeiten = 0, [0]
        for a in abstaende_ms:
            t += int(a * 1e6)
            zeiten.append(t)
        return dict(pn_werkzeug.auswerten(zeiten), richtung=richtung)

    def test_urteil(self):
        gut = self.strom("SPS -> Geraet", [8] * 500)
        self.assertEqual((gut["takt_ms"], gut["laenger_als_2_takte"]), (8.0, 0))
        faelle = (([8] * 500 + [15], "STABIL"), ([8] * 500 + [18], "KNAPP"), ([8] * 500 + [30], "NICHT STABIL"))
        for abstaende, urteil in faelle:
            self.assertTrue(pn_werkzeug.bewertung([gut, self.strom("Geraet -> SPS", abstaende)]).startswith(urteil), urteil)
        self.assertTrue(pn_werkzeug.bewertung([gut]).startswith("KEIN DATENAUSTAUSCH"))
        self.assertTrue(pn_werkzeug.bewertung([]).startswith("KEIN DATENAUSTAUSCH"))

    def test_dcp_antwort(self):
        bl = (bytes.fromhex("0201000c0000") + b"AXC F 2152" + bytes.fromhex("020200070000") + b"sps-1\0"
              + bytes.fromhex("02030006000000b00142") + bytes.fromhex("0204000400000200")
              + bytes.fromhex("0102000e0001c0a80233ffff0000c0a80201"))
        d = bytes.fromhex("feff050100000001") + b"\0\0" + len(bl).to_bytes(2, "big") + bl
        self.assertEqual(pn_werkzeug.dcp_antwort_lesen(d + b"\0" * 6),
                         {"name": "sps-1", "hersteller": "AXC F 2152", "ip": "192.168.2.51", "maske": "255.255.0.0",
                          "kennung": "00b0/0142", "rolle": "Steuerung"})
        self.assertIsNone(pn_werkzeug.dcp_antwort_lesen(b"\xfe\xfe\x05\x00" + bytes(12)))


class FalscheSteuerung:
    """Zustand wie iRC (GSig zaehlt ab 0, LOW und id 0 fehlen in der Antwort); der Test schaltet."""

    def __init__(self, felder):
        self.felder, self.an, self.sperre = felder, set(), threading.Lock()

    def zustand(self):
        with self.sperre:
            z = {"GSigs": [{"id": n} if n else {} for n in range(20)], "DOuts": [{"id": n} if n else {} for n in range(20)]}
            for liste, nr in self.an:
                for f in self.felder.get(liste, ()):
                    z[liste][nr][f] = "HIGH"
            return z


class FalscherBericht(list):
    def __getattr__(self, art):
        return lambda was, text="", daten=None: self.append((art, was, text))


class TestRueckweg(unittest.TestCase):
    def lauf(self, felder, strom_fehler=False):
        st = FalscheSteuerung(felder)
        schritte = iter([("GSigs", 10), ("GSigs", 11), ("DOuts", 10)])

        def eingabe(_):
            ziel = next(schritte)
            threading.Timer(0.3, lambda: st.an.add(ziel)).start()
            threading.Timer(0.6, lambda: st.an.discard(ziel)).start()
            return ""

        def strom():
            if strom_fehler:
                raise RuntimeError("Unimplemented")
            while True:
                threading.Event().wait(0.02)
                yield st.zustand()
        b = FalscherBericht()
        e = gsig_rueckweg.ablauf(b, gsig_rueckweg.Beobachter(st.zustand, strom, takt=0.02), eingabe, lambda *a: None, zeit=2)
        return e, b

    def test_gsig_nur_als_target_state(self):
        e, b = self.lauf({"GSigs": ["target_state"], "DOuts": ["state", "target_state"]})
        self.assertEqual(e["GSig von Hand"], ["Abfrage/target_state", "Strom/target_state"])
        self.assertEqual(len(e["DOut von Hand"]), 4)
        self.assertIn(("info", "Folgerung", "Rueckweg ueber GSig moeglich"), b)
        self.assertTrue(any(x[0] == "ok" and "GSig [11]" in x[2] for x in b))   # Nummer wie in iRC

    def test_nur_dout_und_strom_fehlt(self):
        e, b = self.lauf({"DOuts": ["state"]}, strom_fehler=True)
        self.assertEqual((e["GSig von Hand"], e["GSig im Programm"], e["DOut von Hand"]), ([], [], ["Abfrage/state"]))
        self.assertTrue(any(x[1] == "Folgerung" and "Rueckweg ueber DOut" in x[2] for x in b))
        self.assertIn(("fehler", "Weg Strom", "Unimplemented"), b)


@unittest.skipUnless(MIT_GRPC, "grpcio/protobuf fehlen")
class TestRueckwegGegenNachbau(unittest.TestCase):
    """Ganzer Aufruf ueber echtes gRPC: Der Server schaltet GSig 11 (Nummer 10) und meldet es nur als target_state."""

    def test_main(self):
        import json
        import tempfile
        import time
        from concurrent import futures
        from unittest import mock

        import grpc
        import probetest_sps
        k = probetest_sps._api_klassen()[0]
        beginn = []

        def zustand(_=None, __=None):
            an = bool(beginn) and 0.5 < time.monotonic() - beginn[0] < 1.0
            return k["RobotState"](GSigs=[k["GSig"](id=n, target_state=int(an and n == 10)) for n in range(20)])

        def strom(_, kontext):
            while kontext.is_active():
                yield zustand()
                time.sleep(0.02)

        def weg(art, rein, f):
            return art(f, request_deserializer=k[rein].FromString, response_serializer=lambda x: x.SerializeToString())
        server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
        server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler("robotcontrolapp.RobotControlApp", {
            "GetSystemInfo": weg(grpc.unary_unary_rpc_method_handler, "SystemInfoRequest",
                                 lambda r, c: k["SystemInfo"](version="V980-TEST")),
            "GetRobotState": weg(grpc.unary_unary_rpc_method_handler, "RobotStateRequest", zustand),
            "GetRobotStateStream": weg(grpc.unary_stream_rpc_method_handler, "RobotStateRequest", strom)}),))
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()

        def eingabe(_):
            if beginn:
                return "u"
            beginn.append(time.monotonic())
            return ""
        try:
            with tempfile.TemporaryDirectory() as ordner:
                bericht = os.path.join(ordner, "b.json")
                with mock.patch("builtins.input", eingabe), mock.patch("builtins.print"), mock.patch.object(
                        sys, "argv", ["x", "--ziel", "127.0.0.1", "--port", str(port), "--zeit", "5", "--bericht", bericht]):
                    self.assertEqual(gsig_rueckweg.main(), 0)
                with open(bericht, encoding="utf-8") as f:
                    text = json.dumps(json.load(f), ensure_ascii=False)
        finally:
            server.stop(None)
        self.assertIn("GSig [11] kommt an ueber: Abfrage/target_state, Strom/target_state", text)
        self.assertIn("Rueckweg ueber GSig moeglich", text)


if __name__ == "__main__":
    unittest.main()
