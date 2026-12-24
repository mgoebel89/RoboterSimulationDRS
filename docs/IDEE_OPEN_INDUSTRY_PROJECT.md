# Idee für später: SPS-Anlagen mit dem Open Industry Project simulieren

Stand 22.12.2026. Nur ein Vermerk, nichts davon ist umgesetzt. Grundlage sind Quellcode und Doku von
[Open Industry Project](https://github.com/Open-Industry-Project/Open-Industry-Project) (OIP, MIT-Lizenz);
eine SPS war nicht angebunden.

**Idee:** Förderanlagen und eigene Maschinen in 3D simulieren und von einer SPS steuern lassen, getrennt von den
Robotersimulationen. Vorgesehen ist die **Desktop-App** (Windows oder Linux), nicht der Container.

## Was möglich ist

- **OPC UA:** in der Desktop-App eingebaut. OIP ist Client und findet die Variablen der SPS über ihren Namen. Nur
  anonym und ohne Verschlüsselung; so war die AXCF 2152 am 27.10.2026 erreichbar.
- **Ohne echte SPS:** eingebaute SPS mit einem Teil des Sprachumfangs von ST, KOP, FUP und Ablaufsprache.
- **Eigene Bauteile und Maschinen:** Import von STEP, GLB, USD und URDF (Roboter), dazu Achsen, Kollisionskörper,
  Sensoren und SPS-Signale; eigene Logik in „OIP Script“. Magazin, Basisplatte, Sensorhalter M12 und EGP 40 aus `cad/`
  ließen sich mit dem OIP-Werkzeug von STEP nach GLB umwandeln.

## Was nicht geht

- **Profinet:** kann OIP nicht. Nötig wäre ein eigener Dienst, der sich als Profinet-Gerät meldet, wie für den ReBeL
  geplant ([TODO](TODO.md)).
- **OPC UA im Browser:** die Browser-Fassung bringt es nicht mit. Dafür bräuchte es einen eigenen Dienst im Container.
- **Webots-Welten** lassen sich nicht übernehmen, die STEP-Dateien schon.

## Vor einer Umsetzung klären

- Der Linux-Download (`.deb`, AppImage) war laut README noch der Stand vor dem Umbau auf Rust; die aktuelle Fassung
  muss man selbst bauen. Sie braucht unter Linux eine Grafikkarte bzw. einen Treiber mit Vulkan.
- OPC UA mit der AXCF 2152 ausprobieren (Variablen mit OPC-Haken).
- Kleine Werkstücke: Die mitgelieferten Teile haben Lagerhallen-Maßstab, die Simulation kleiner Teile ist ungeprüft.
- Mehrere Schüler: je Simulation eine eigene SPS oder eigene Variablen, sonst überschreiben sie sich gegenseitig.
- OIP ändert sich fast täglich: eine feste Version verwenden und Projekte vor Updates sichern.
