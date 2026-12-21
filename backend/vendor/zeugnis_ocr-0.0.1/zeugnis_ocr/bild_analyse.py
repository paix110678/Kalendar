from pathlib import Path
import cv2
import numpy as np


def _lade_graustufenbild(quelle: str | Path | bytes) -> np.ndarray:
  if isinstance(quelle, (bytes, bytearray)):
    puffer = np.frombuffer(quelle, dtype=np.uint8)
    grau = cv2.imdecode(puffer, cv2.IMREAD_GRAYSCALE)
  else:
    grau = cv2.imread(str(quelle), cv2.IMREAD_GRAYSCALE)

  if grau is None:
    raise ValueError("Bild konnte nicht geladen oder dekodiert werden.")
  return grau


def spalte_zeile_in_fach_und_note(
    zeile_sw: np.ndarray, zeichen_hoehe: float
) -> tuple[np.ndarray, np.ndarray]:
  inv = cv2.bitwise_not(zeile_sw)
  spalten_summe = np.sum(inv > 0, axis=0)
  tinte_x = np.where(spalten_summe > 0)[0]

  if len(tinte_x) == 0:
    return zeile_sw, zeile_sw

  noten_ende = int(tinte_x[-1])
  noten_start = int(tinte_x[0])
  aktuelle_luecke = 0
  mindest_luecke = max(6, int(zeichen_hoehe * 0.8))
  max_noten_breite = max(12, int(zeichen_hoehe * 1.5))
  trenn_x = None

  for x in range(noten_ende, -1, -1):
    if spalten_summe[x] == 0:
      aktuelle_luecke += 1
      if aktuelle_luecke >= mindest_luecke:
        noten_start = x + aktuelle_luecke
        if noten_ende - noten_start + 1 <= max_noten_breite:
          trenn_x = max(1, noten_start - (mindest_luecke // 2))
        break
    else:
      aktuelle_luecke = 0

  if trenn_x is None:
    return zeile_sw, np.full_like(zeile_sw, 255)

  links = zeile_sw[:, :trenn_x]
  rechts = zeile_sw[:, noten_start : noten_ende + 1]

  links_tinte = np.where(np.sum(cv2.bitwise_not(links) > 0, axis=0) > 0)[0]
  if len(links_tinte) > 0:
    links = links[:, : links_tinte[-1] + 1]

  rechts_tinte_y = np.where(np.sum(cv2.bitwise_not(rechts) > 0, axis=1) > 0)[0]
  if len(rechts_tinte_y) > 0:
    rechts = rechts[rechts_tinte_y[0] : rechts_tinte_y[-1] + 1, :]

  return links, rechts


def _finde_spalten_grenzen(
    inv: np.ndarray, zeichen_hoehe: float
) -> list[tuple[int, int]]:
  hoehe, breite = inv.shape
  tabelle_ab_y = int(hoehe * 0.20)
  suche_start = int(breite * 0.42)
  suche_ende = int(breite * 0.65)

  spalten_summe = np.sum(inv[tabelle_ab_y:, suche_start:suche_ende] > 0, axis=0)
  luecken: list[tuple[int, int]] = []
  aktuelle_luecke = 0

  for idx, val in enumerate(spalten_summe):
    if val == 0:
      aktuelle_luecke += 1
    else:
      if aktuelle_luecke > zeichen_hoehe * 1.5:
        luecken.append(
            (aktuelle_luecke, suche_start + idx - (aktuelle_luecke // 2))
        )
      aktuelle_luecke = 0

  if aktuelle_luecke > zeichen_hoehe * 1.5:
    luecken.append((
        aktuelle_luecke,
        suche_start + len(spalten_summe) - (aktuelle_luecke // 2),
    ))

  if luecken:
    trenn_x = max(luecken, key=lambda l: l[1])[1]
    return [(0, trenn_x), (trenn_x, breite)]
  return [(0, breite)]


def extrahiere_zeilen_schnipsel(
    quelle: str | Path | bytes,
) -> tuple[list[np.ndarray], list[np.ndarray], float]:
  grau = _lade_graustufenbild(quelle)
  hoehe, breite = grau.shape

  blur_size = max(15, (breite // 10) | 1)
  hintergrund = cv2.GaussianBlur(grau, (blur_size, blur_size), 0)
  normalisiert = cv2.divide(grau, hintergrund, scale=255)
  _, sw = cv2.threshold(
      normalisiert, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
  )
  inv = cv2.bitwise_not(sw)

  num_labels, _, stats, _ = cv2.connectedComponentsWithStats(inv)
  zeichen_hoehen = [
      stats[i, cv2.CC_STAT_HEIGHT]
      for i in range(1, num_labels)
      if stats[i, cv2.CC_STAT_HEIGHT] > 3 and stats[i, cv2.CC_STAT_WIDTH] > 1
  ]
  zeichen_hoehe = (
      float(np.percentile(zeichen_hoehen, 85)) if zeichen_hoehen else 15.0
  )

  spalten = _finde_spalten_grenzen(inv, zeichen_hoehe)
  wort_kernel = cv2.getStructuringElement(
      cv2.MORPH_RECT,
      (max(3, int(zeichen_hoehe * 1.8)), max(1, int(zeichen_hoehe * 0.2))),
  )

  zeilen_kandidaten: list[list[int]] = []
  for start_x, end_x in spalten:
    spalte_inv = inv[:, start_x:end_x]
    verschmolzen = cv2.dilate(spalte_inv, wort_kernel, iterations=1)
    konturen, _ = cv2.findContours(
        verschmolzen, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    boxen = [
        [start_x + x, y, start_x + x + w, y + h]
        for k in konturen
        for x, y, w, h in [cv2.boundingRect(k)]
        if w > zeichen_hoehe * 0.3 and h > zeichen_hoehe * 0.15
    ]

    boxen.sort(key=lambda b: (b[1] + b[3]) / 2)
    zeilen_gruppen: list[list[int]] = []
    for box in boxen:
      y_mitte = (box[1] + box[3]) / 2
      for gruppe in zeilen_gruppen:
        g_y_mitte = (gruppe[1] + gruppe[3]) / 2
        if abs(y_mitte - g_y_mitte) < zeichen_hoehe * 0.6:
          gruppe[0] = min(gruppe[0], box[0])
          gruppe[1] = min(gruppe[1], box[1])
          gruppe[2] = max(gruppe[2], box[2])
          gruppe[3] = max(gruppe[3], box[3])
          break
      else:
        zeilen_gruppen.append(list(box))

    zeilen_kandidaten.extend(zeilen_gruppen)

  zeilen_kandidaten.sort(key=lambda box: (box[1] + box[3]) / 2)
  zeilen_gruppen: list[list[int]] = []
  for box in zeilen_kandidaten:
    y_mitte = (box[1] + box[3]) / 2
    for gruppe in zeilen_gruppen:
      g_y_mitte = (gruppe[1] + gruppe[3]) / 2
      if abs(y_mitte - g_y_mitte) < zeichen_hoehe * 0.6:
        gruppe[0] = min(gruppe[0], box[0])
        gruppe[1] = min(gruppe[1], box[1])
        gruppe[2] = max(gruppe[2], box[2])
        gruppe[3] = max(gruppe[3], box[3])
        break
    else:
      zeilen_gruppen.append(list(box))

  alle_rahmen: list[tuple[int, int, int, int]] = []
  if zeilen_gruppen:
    median_breite = float(np.median([z[2] - z[0] for z in zeilen_gruppen]))
    pad = max(3, int(zeichen_hoehe * 0.25))
    for x1, y1, x2, y2 in zeilen_gruppen:
      zw, zh = x2 - x1, y2 - y1
      if zw >= median_breite * 0.75:
        fx = max(0, x1 - pad)
        fy = max(0, y1 - pad)
        fw = min(breite - fx, zw + 2 * pad)
        fh = min(hoehe - fy, zh + 2 * pad)
        alle_rahmen.append((fx, fy, fw, fh))

  fach_bilder: list[np.ndarray] = []
  noten_bilder: list[np.ndarray] = []
  for rx, ry, rw, rh in alle_rahmen:
    ausschnitt = sw[ry : ry + rh, rx : rx + rw]
    f_img, n_img = spalte_zeile_in_fach_und_note(ausschnitt, zeichen_hoehe)
    fach_bilder.append(f_img)
    noten_bilder.append(n_img)

  return fach_bilder, noten_bilder, zeichen_hoehe
