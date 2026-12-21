import cv2
import numpy as np

def _dekodiere_bild_bytes(bild_bytes: bytes | bytearray) -> np.ndarray:
  """Dekodiert Bild-Bytes (PNG/JPG/WebP) ausschließlich im Arbeitsspeicher."""
  if not isinstance(bild_bytes, (bytes, bytearray)) or len(bild_bytes) == 0:
    raise ValueError("Erwartet nicht-leere Bild-Bytes (bytes/bytearray).")

  puffer = np.frombuffer(bild_bytes, dtype=np.uint8)
  grau = cv2.imdecode(puffer, cv2.IMREAD_GRAYSCALE)
  if grau is None:
    raise ValueError("Bild-Bytes konnten nicht dekodiert werden.")
  return grau

def _entferne_fuellpunkte(
    sw_bild: np.ndarray, zeichen_hoehe: float
) -> np.ndarray:
  """Entfernt winzige Füllpunkte ('........') und Staubpixel aus dem Schwarz-Weiß-Bild."""
  inv = cv2.bitwise_not(sw_bild)
  num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(inv)
  bereinigt_inv = np.zeros_like(inv)

  min_hoehe = max(4, int(zeichen_hoehe * 0.35))

  for i in range(1, num_labels):
    w = stats[i, cv2.CC_STAT_WIDTH]
    h = stats[i, cv2.CC_STAT_HEIGHT]
    # Buchstaben, Ziffern und waagerechte Bindestriche ("----") behalten; Punkte entfernen
    if h >= min_hoehe or (w > h * 1.2 and w >= zeichen_hoehe * 0.4):
      bereinigt_inv[labels == i] = 255

  return cv2.bitwise_not(bereinigt_inv)

def _trimme_weissen_rand(ausschnitt: np.ndarray) -> np.ndarray:
  """Schneidet überflüssigen weißen Rand um ein ausgeschnittenes Wort/Ziffer ab."""
  inv = cv2.bitwise_not(ausschnitt)
  ys, xs = np.where(inv > 0)
  if len(ys) == 0 or len(xs) == 0:
    return ausschnitt
  return ausschnitt[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]

def extrahiere_zeilen_schnipsel(
    bild_bytes: bytes | bytearray,
) -> tuple[list[np.ndarray], list[np.ndarray], float]:
  """Erkennt alle Einzelrahmen (Fächer und Noten), gruppiert sie nach Zeilenhöhe

  und bildet fortlaufend Paare (Rahmen 1 + Rahmen 2 = Fach + Note).
  """
  grau = _dekodiere_bild_bytes(bild_bytes)
  hoehe, breite = grau.shape

  # 1. Dynamische Beleuchtungskorrektur & Otsu-Binarisierung
  blur_size = max(15, (breite // 10) | 1)
  hintergrund = cv2.GaussianBlur(grau, (blur_size, blur_size), 0)
  normalisiert = cv2.divide(grau, hintergrund, scale=255)
  _, sw = cv2.threshold(
      normalisiert, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
  )
  inv = cv2.bitwise_not(sw)

  # 2. Buchstabenhöhe dynamisch aus dem Bild messen
  num_labels, _, stats, _ = cv2.connectedComponentsWithStats(inv)
  zeichen_hoehen = [
      stats[i, cv2.CC_STAT_HEIGHT]
      for i in range(1, num_labels)
      if stats[i, cv2.CC_STAT_HEIGHT] > 3 and stats[i, cv2.CC_STAT_WIDTH] > 1
  ]
  zeichen_hoehe = (
      float(np.percentile(zeichen_hoehen, 85)) if zeichen_hoehen else 15.0
  )

  # 3. Füllpunkte (".....") entfernen, damit nur Fach-Rahmen und Noten-Rahmen übrig bleiben
  sw_sauber = _entferne_fuellpunkte(sw, zeichen_hoehe)
  inv_sauber = cv2.bitwise_not(sw_sauber)

  # 4. Zusammengehörige Wörter eines Fachs verbinden (Kernel = 1.6x Buchstabenhöhe),
  #    aber die Lücke zwischen Fach und Note offen lassen
  wort_kernel = cv2.getStructuringElement(
      cv2.MORPH_RECT,
      (max(3, int(zeichen_hoehe * 1.6)), max(1, int(zeichen_hoehe * 0.25))),
  )
  verschmolzen = cv2.dilate(inv_sauber, wort_kernel, iterations=1)
  konturen, _ = cv2.findContours(
      verschmolzen, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
  )

  # Alle Einzelrahmen sammeln
  rahmen_liste = []
  for k in konturen:
    x, y, w, h = cv2.boundingRect(k)
    if w >= zeichen_hoehe * 0.25 and h >= zeichen_hoehe * 0.15:
      rahmen_liste.append({
          "x1": x,
          "y1": y,
          "x2": x + w,
          "y2": y + h,
          "ym": y + h / 2.0,
      })

  # 5. Rahmen nach Zeilenhöhe (Y-Mitte) gruppieren und innerhalb jeder Zeile von links nach rechts sortieren
  rahmen_liste.sort(key=lambda r: r["ym"])
  zeilen: list[list[dict]] = []

  for r in rahmen_liste:
    for zeile in zeilen:
      zeilen_ym = float(np.mean([item["ym"] for item in zeile]))
      if abs(r["ym"] - zeilen_ym) < zeichen_hoehe * 0.65:
        zeile.append(r)
        break
    else:
      zeilen.append([r])

  # 6. In jeder Textzeile immer zwei aufeinanderfolgende Rahmen als Paar (Fach + Note) nehmen
  # (Einzelne Rahmen ohne Partner, z.B. "PFLICHTUNTERRICHT", werden ignoriert)
  paare: list[tuple[dict, dict]] = []
  for zeile in zeilen:
    zeile.sort(key=lambda r: r["x1"])
    for i in range(0, len(zeile) - 1, 2):
      paare.append((zeile[i], zeile[i + 1]))

  # 7. Optional: Paare nach Spalten sortieren (erst linke Spalte von oben nach unten, dann rechte)
  paare.sort(
      key=lambda p: (round(p[0]["x1"] / max(1.0, zeichen_hoehe * 5.0)), p[0]["y1"])
  )

  # 8. Bildschnipsel ausschneiden
  fach_bilder: list[np.ndarray] = []
  noten_bilder: list[np.ndarray] = []
  pad = max(2, int(zeichen_hoehe * 0.15))

  for fach_r, note_r in paare:
    fx1 = max(0, fach_r["x1"] - pad)
    fy1 = max(0, fach_r["y1"] - pad)
    fx2 = min(breite, fach_r["x2"] + pad)
    fy2 = min(hoehe, fach_r["y2"] + pad)

    nx1 = max(0, note_r["x1"] - pad)
    ny1 = max(0, note_r["y1"] - pad)
    nx2 = min(breite, note_r["x2"] + pad)
    ny2 = min(hoehe, note_r["y2"] + pad)

    fach_bilder.append(_trimme_weissen_rand(sw_sauber[fy1:fy2, fx1:fx2]))
    noten_bilder.append(_trimme_weissen_rand(sw_sauber[ny1:ny2, nx1:nx2]))

  return fach_bilder, noten_bilder, zeichen_hoehe
