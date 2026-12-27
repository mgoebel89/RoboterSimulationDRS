# Probetest Profinet (AXCF 2152 ↔ Container) und Rückweg aus iRC

Bevor die Profinet-Kopplung (Stufe G4) gebaut wird, klären zwei Versuche, ob sie trägt:

- **Teil A:** Die SPS erkennt ein virtuelles Profinet-Gerät im Container und tauscht mit ihm stabil 2 Byte je
  Richtung aus. iRC und Webots sind daran nicht beteiligt.
- **Teil B:** Ein in iRC geschaltetes Signal kommt im Container an. Beim Schultest am 27.10.2026 war das nicht der Fall.

Die Teile sind unabhängig voneinander. Teil A dauert etwa eine halbe Stunde, Teil B zehn Minuten.

## Teil A: Profinet

Alle Befehle als root im Container. Container, SPS und der PC mit PLCnext Engineer müssen im selben Netz hängen
(gleicher Switch, kein Router dazwischen): Profinet geht nicht über Router.

### 1. Gerät bauen und prüfen (einmalig)

```bash
bash /opt/rebel-sim/tools/profinet/bauen.sh
```

```bash
bash /opt/rebel-sim/tools/profinet/profinet_test.sh selbsttest
```

Am Ende muss „Selbsttest bestanden.“ stehen. Geprüft wird gegen eine nachgebildete Steuerung in einem
abgeschlossenen Netz.

### 2. Netz prüfen

```bash
bash /opt/rebel-sim/tools/profinet/profinet_test.sh netz <IP-der-SPS>
```

```bash
bash /opt/rebel-sim/tools/profinet/profinet_test.sh suchen
```

Die SPS muss antworten und in der Liste stehen. Wenn nicht: In Proxmox beim Container unter Netzwerk den Haken
„Firewall“ entfernen, denn das Testgerät hat eine eigene Netzwerkadresse (MAC).

### 3. Gerät starten

```bash
bash /opt/rebel-sim/tools/profinet/profinet_test.sh start
```

### 4. PLCnext Engineer

Am besten ein eigenes Testprojekt verwenden. Die Menünamen stammen aus der englischen Hilfe des Herstellers.

1. **File > Import > Import GSDML File(s)...** und
   `tools/profinet/GSDML-V2.4-DRS-ReBeL-Simulation-20261227.xml` wählen.
   Das Gerät erscheint in COMPONENTS unter **Network > Local**.
2. Das Gerät „ReBeL-Simulation“ im PLANT auf den Knoten **Profinet** ziehen. Das Modul „Kopplung 2 Byte“ steckt schon.
3. Im Gerät unter **Settings > Ethernet** die IP-Adresse prüfen. PLCnext Engineer vergibt automatisch die nächste
   Adresse aus dem IP-Bereich des Projekts. Sie muss **im Netz wirklich frei** sein und außerhalb des Bereichs liegen,
   den der Router verteilt.
4. Doppelklick auf **Profinet**, Editor **Online Devices**, Netzwerkkarte wählen, **Scan the network**. Das gefundene Gerät
   `rebel-sim` dem Projektgerät zuordnen und die Projekteinstellungen auf das Gerät übertragen
   (**Apply the project device settings to the online device settings**). Der Status muss „OK“ werden.
5. Doppelklick auf **Profinet**, Editor **Interface List**: **Reduction ratio** so wählen, dass die (nur angezeigte)
   Update time 8 ms beträgt. Den **Monitor factor** auf der Vorgabe lassen und seinen Wert notieren.
6. Doppelklick auf **Profinet**, **Settings > Update tasks**: eine zyklische Task wählen. Ohne Auswahl
   aktualisiert PLCnext die Variablen nur alle 50 ms.
7. In der **Data List** des Geräts die Prozessdaten mit Variablen verbinden, am einfachsten die ganzen Bytes:

   | Prozessdatum | Richtung | Inhalt im Test |
   |---|---|---|
   | SPS an Roboter Byte 0 | Ausgang der SPS | frei, zum Beispiel 5 schreiben |
   | SPS an Roboter Byte 1 | Ausgang der SPS | frei |
   | Roboter an SPS Byte 0 | Eingang der SPS | Spiegel von „SPS an Roboter Byte 0“ |
   | Roboter an SPS Byte 1 | Eingang der SPS | Lebenszähler, +1 alle 500 ms |

   Bei einzelnen Bits auf die Spalte **Offset** (Byte.Bit) achten, nicht auf die Reihenfolge: Seit Version 2023.0
   listet PLCnext Engineer das höchste Bit zuerst.
8. Projekt übertragen und starten.

### 5. Beobachten und messen

Zustand des Geräts (`verbunden`, empfangene und gesendete Bytes, letzte Meldungen):

```bash
bash /opt/rebel-sim/tools/profinet/profinet_test.sh status
```

Taktmessung über 60 Sekunden, einmal in Ruhe und einmal, während eine Simulation läuft:

```bash
bash /opt/rebel-sim/tools/profinet/profinet_test.sh messen 60
```

| Prüfung | Erwartung | Ergebnis |
|---|---|---|
| Gerät wird beim Netzscan gefunden | `rebel-sim` in der Liste | |
| Gerät geht in Betrieb | grün im PLANT, `status` zeigt `"verbunden": true` | |
| Ausgangsbyte ändern | Spiegelbyte zieht sofort nach | |
| Lebenszähler | zählt gleichmäßig zweimal je Sekunde | |
| `messen 60` in Ruhe | STABIL | |
| `messen 60` mit laufender Simulation | STABIL oder KNAPP | |
| SPS auf STOP, dann RUN | Bytes gehen auf 0, danach läuft es weiter | |
| Netzwerkkabel der SPS 10 s ziehen | `trennungen` +1, danach von selbst wieder verbunden | |
| 30 Minuten laufen lassen | `trennungen` unverändert | |

Maßgeblich ist das Urteil von `messen`. Der Wert `laengste_pause_ms` in `status` gilt nur für die letzte Sekunde und enthält
kurz nach einem Wiederverbinden auch die Trennzeit.

Meldet die Messung KNAPP oder NICHT STABIL, die Messung mit 16 ms und 32 ms Update time wiederholen. Für Taster und
Signale reicht das.

Bricht die Steuerung **mitten im Verbindungsaufbau** ab, lehnt das Gerät neue Verbindungen ab, bis die von der SPS
vorgegebene Anlaufzeit um ist (im Versuch mit 10 s Vorgabe genau 10 s). Das ist kein Fehler im Netz; einfach warten
oder das Gerät mit `stop` und `start` neu starten.

### 6. Beenden

```bash
bash /opt/rebel-sim/tools/profinet/profinet_test.sh stop
```

Ein Neustart des Containers entfernt das Testgerät ebenfalls. Name und IP-Adresse bleiben gespeichert, bis man
`profinet_test.sh vergessen` aufruft.

## Teil B: Rückweg aus iRC

Voraussetzung: iRC läuft auf dem PC, die App `WebotsSim` ist installiert und eingeschaltet.

```bash
/opt/rebel-sim-probe/bin/python3 /opt/rebel-sim/tools/gsig_rueckweg.py --ziel <IP-des-PCs-mit-iRC> --bericht /tmp/gsig_rueckweg.json
```

Das Skript liest nur. Es bittet nacheinander darum, GSig 11 von Hand, GSig 12 aus einem kleinen Programm und DOut 11 von
Hand zu schalten, und meldet, auf welchem Weg das Signal ankommt. Am Ende steht die Folgerung:

- **Rückweg über GSig möglich:** Es bleibt beim Konzept.
- **Rückweg über DOut bauen:** GSig kommt nicht an, digitale Ausgänge schon.
- **Kein Signal angekommen:** Verbindung oder App prüfen und wiederholen.

## Was vorab geprüft ist (27.12.2026, Testcontainer)

- Bau und Selbsttest: Erkennung, Name und IP-Vergabe, Verbindungsaufbau, Spiegel, Lebenszähler, Abmelden, harter
  Abbruch und Wiederverbinden. 1250 Telegramme im 8-ms-Takt, größter Abstand 8,2 ms; mit Rechenlast auf drei von vier
  Kernen 10,1 ms.
- Im echten Netz: Die AXCF 2152 antwortet der Testkarte, die Profinet-Suche findet SPS und Testgerät.
- **Noch offen:** alles in PLCnext Engineer (GSDML-Import, Betrieb an der echten SPS) und Teil B an einem echten iRC.

## Grenzen dieses Versuchsaufbaus

- Es gibt genau ein Gerät. Mehrere Plätze kommen erst beim eigentlichen Bau.
- Die GSDML benutzt die Hersteller- und Gerätenummer der Beispielanwendung des Profinet-Stacks (0x0493/0x0002). Das ist
  nur für Versuche im eigenen Netz gedacht.
- Der Stack ist p-net v0.2.0 (April 2022). Neuere öffentliche Fassungen sind nur eine nicht baubare
  Evaluierungsversion. Lizenz: siehe `LIZENZEN.md`.
