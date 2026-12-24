# Offene Aufgaben

## 1. Profinet-Dienst für den ReBeL (nächster Schritt)

Stand 24.12.2026: Konzept fertig, nichts gebaut, nichts getestet.

**Ziel:** Der ReBeL erscheint an der SPS (Phoenix Contact AXCF 2152) als Profinet-Gerät. Ein Dienst auf einem Linux-PC
übersetzt zwischen Profinet und der App-Schnittstelle von iRC, für simulierte und echte Roboter gleich:

```
SPS ⇄ Profinet ⇄ Dienst (Linux-PC) ⇄ App-Schnittstelle, Port 5000 ⇄ iRC
```

### Signale (Vorschlag)

| SPS → ReBeL | ReBeL → SPS |
|---|---|
| 16 freie Bits → globale Signale (GSig) | 16 freie Bits ← globale Signale (GSig) |
| Start, Stopp, Pause, Quittieren, Motoren ein | bereit, Programm läuft, pausiert, Störung |
| Programmnummer, Geschwindigkeit in % | aktive Programmnummer |
| 4 Zahlenwerte → Programmvariablen in iRC | Verbindung zu iRC in Ordnung |

### Reihenfolge

- [ ] **Profinet allein testen**, ohne Roboter: Beispielgerät `typed_bringup` von pnio an der AXCF 2152 (Ablauf unten).
      Kommt keine Verbindung zustande, dasselbe mit p-net versuchen; klappt auch das nicht, bleibt es bei OPC UA.
- [ ] **Dienst, erste Fassung:** nur die freien Bits, der Zustand und die Verbindung zu iRC, keine Bewegung; gegen iRC
      in der Simulation. Der Bau kann vor dem Profinet-Test beginnen, ist aber erst danach an der SPS prüfbar.
- [ ] **Programmwahl, Start, Stopp, Pause**, weiter in der Simulation.
- [ ] **Echter ReBeL:** erst nur Signale, dann Bewegung mit niedriger Geschwindigkeit, Not-Halt in Reichweite.

### Festlegungen

- **Profinet-Stack:** [pnio](https://github.com/core-engineering/pnio-rs) (Rust, MIT oder Apache 2.0), angesehen in
  Version 0.2.1, Commit `bf7b51e`. Laut Projekt nur an einer S7-1500 mit TIA erprobt. Ausweichlösung:
  [p-net](https://github.com/rtlabs-com/p-net) (C, GPLv3 oder kommerziell).
- **Vorhanden im Repository:** `tools/irc_app.py` (Verbindung, GSigs setzen und lesen), `tools/probetest_sps.py`
  (Programm laden/starten/stoppen, Variablen), `tools/irc_api/` (Beschreibung der Schnittstelle).
- **Zählweise:** Signal n der App-Schnittstelle ist in iRC das globale Signal n+1.
- **Verbindungsabbruch:** SPS weg → Programm stoppen und Signale auf 0. iRC weg → Störung an die SPS melden.
- **Sicherheit:** Die Kopplung ist keine Sicherheitsfunktion, Not-Halt und Schutzeinrichtungen wirken unabhängig davon.
- **Netz:** eigenes Labornetz ohne echte Anlagen, Kabel statt WLAN. Der Dienst braucht direkten Zugriff auf die
  Netzwerkkarte, deshalb zuerst ein eigener Linux-PC und nicht der Proxmox-Container.
- **Rechtliches:** nur die Entwicklungskennung von pnio im Labor, keine Gerätedateien oder Kennungen anderer Hersteller,
  kein Profinet-Logo. Vor einer Weitergabe an andere Schulen bei PI nachfragen.

### Offene Fragen

- Arbeitet pnio mit der AXCF 2152 zusammen, und nimmt PLCnext Engineer die Gerätedatei (GSDML) an?
- Lizenz der App-Schnittstelle am echten ReBeL: In der Simulation meldete iRC rund 30 Minuten Testdauer.
- Ergebnisse der App-Schnittstelle am echten ReBeL (Messkoffer, Schritt 5) stehen nicht im Repository.
- Welche iRC-Programme gehören zu welcher Programmnummer, und wo wird das eingestellt?
- Reaktionszeit über die App-Schnittstelle messen; für schnelle Regelungen ist der Weg nicht gedacht.

### Ablauf Profinet-Test

Aus der Doku von pnio abgeleitet, noch nicht ausgeführt. Gebraucht werden ein Linux-PC mit Rust, die AXCF 2152 mit
PLCnext Engineer und Wireshark zur Fehlersuche. Schnittstelle `enp1s0` und die IP sind Beispiele.

```bash
git clone https://github.com/core-engineering/pnio-rs.git && cd pnio-rs && git checkout bf7b51e
cargo build --release -p pnio --example gen_gsdml --example typed_bringup
./target/release/examples/gen_gsdml --out .
```

In PLCnext Engineer die erzeugte Datei importieren und das Gerät einfügen: Name `pnio-dev`, feste IP, etwa 16 ms
Aktualisierungszeit. Variablen zuordnen, Projekt übertragen. Der PC bekommt dieselbe feste IP, dann:

```bash
sudo ./target/release/examples/typed_bringup --iface enp1s0 --ip 192.168.2.60 --max-rx-interval-us 50000
```

Das Beispiel schickt 32 Bits und 16 Real-Werte aus der SPS als Eingänge zurück. Bestanden, wenn:

- [ ] die SPS das Gerät ohne Fehler meldet
- [ ] ein gesetztes Ausgangsbit als Eingangsbit zurückkommt, ein Real-Wert ebenso
- [ ] die SPS nach dem Ziehen des Kabels den Ausfall meldet und sich danach wieder verbindet
- [ ] es eine Schulstunde ohne Abbruch läuft

### Alternative nur für den echten ReBeL

Die eingebaute Steuerung hat laut igus einen Modbus-TCP-Server (Port 502, lizenzpflichtig), iRC am PC nicht. Die SPS
könnte den Roboter damit direkt ansprechen oder über einen fertigen Koppler Profinet/Modbus TCP. Vorher prüfen, ob die
Lizenz freigeschaltet ist.

## Ideen für später

- [SPS-Anlagen mit dem Open Industry Project simulieren](IDEE_OPEN_INDUSTRY_PROJECT.md)
