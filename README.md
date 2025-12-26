# mood

Ein Terminal-GIF-Player mit mehreren Render-Modi.

![Terminal GIF Player](https://img.shields.io/badge/Python-3.7+-blue)

## Features

- **Mehrere Render-Modi:**
  - iTerm2 Inline Images (beste Qualität)
  - Half-Block Characters (2x vertikale Auflösung)
  - Standard Block-Rendering

- **Steuerung:**
  - `q` - Beenden
  - `n` - Nächstes GIF
  - `p` - Vorheriges GIF
  - `r` - Random-Modus (wechselt alle 10 Sekunden)
  - `m` - Render-Modus wechseln
  - `a` - GIF hinzufügen
  - `h` - Hilfe anzeigen

## Installation

```bash
# Repository klonen
git clone https://github.com/clarkonex/mood.git
cd mood

# Virtual Environment erstellen (optional)
python3 -m venv venv
source venv/bin/activate

# Abhängigkeiten installieren
pip install Pillow
```

## Verwendung

```bash
# Im Projektverzeichnis ausführen
python3 gifplayer.py

# Oder mit eigenem GIF-Verzeichnis
python3 gifplayer.py /pfad/zu/gifs/
```

## Anforderungen

- Python 3.7+
- Pillow
- Terminal mit True Color Support (empfohlen: iTerm2 für beste Qualität)

## Lizenz

MIT
