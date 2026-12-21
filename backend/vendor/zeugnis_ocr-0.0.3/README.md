# zeugnis-ocr (v0.0.3)

Schnelle, vollständig im Arbeitsspeicher (In-Memory) laufende Python-Bibliothek zum Auslesen von Schulfächern und Einzelnoten aus zugeschnittenen Zeugnis-Tabellen.

## Eigenschaften
- **100 % In-Memory:** Verarbeitet Bild-Bytes (`bytes` / `bytearray`) direkt im RAM – es werden keine Dateien auf die Festplatte geschrieben.
- **Dynamische Bildanalyse:** Entfernt automatisch Schatten sowie graue Tabellenhintergründe, erkennt ein- und zweispaltige Layouts und trennt Fachnamen von Einzelnoten.
- **Schnell & ressourcenschonend:** Läuft in unter einer Sekunde auf dem Raspberry Pi 5 (Linux mit `tesseract-ocr`) sowie lokal unter Windows.

## Systemvoraussetzungen
- Python `>= 3.10`
- **Linux / Raspberry Pi 5:** Systempaket `tesseract-ocr` und `tesseract-ocr-deu`
  ```bash
  sudo apt update && sudo apt install -y tesseract-ocr tesseract-ocr-deu
  ```
- **Windows:** Keine zusätzliche Systeminstallation nötig (nutzt die integrierte Windows-OCR-Engine).

## Installation aus lokalem Paket
```bash
pip install zeugnis_ocr-0.0.3.tar.gz
```

## Verwendung
Die Funktion `zeugnis_auslesen_json` erwartet den Bildausschnitt als Bytes und gibt direkt einen JSON-String zurück:

```python
from zeugnis_ocr import zeugnis_auslesen_json

# Beispiel: Bild-Bytes aus einem HTTP-Upload oder Speicherpuffer
with open("test.png", "rb") as f:
    bild_bytes = f.read()

json_ergebnis = zeugnis_auslesen_json(bild_bytes)
print(json_ergebnis)
```

### Beispiel-Ausgabe
```json
[
  { "fach": "Deutsch", "note": "3" },
  { "fach": "Englisch", "note": "4" },
  { "fach": "Musik", "note": null }
]
```
