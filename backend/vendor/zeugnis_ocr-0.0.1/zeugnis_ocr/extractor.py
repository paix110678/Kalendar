import base64
import json
import platform
import re
import subprocess
from functools import lru_cache
from pathlib import Path
import cv2
import numpy as np
from .bild_analyse import extrahiere_zeilen_schnipsel


def _ocr_auf_sammelbild(bild_sw: np.ndarray) -> str:
  if platform.system() != "Windows":
    erfolg, png_buffer = cv2.imencode(".png", bild_sw)
    if not erfolg:
      return ""
    prozess = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", "deu", "--psm", "6"],
        input=png_buffer.tobytes(),
        capture_output=True,
        timeout=10,
    )
    if prozess.returncode != 0:
      raise RuntimeError("Tesseract konnte das Bild nicht auslesen.")
    return prozess.stdout.decode("utf-8", errors="replace")

  erfolg, png_buffer = cv2.imencode(".png", bild_sw)
  if not erfolg:
    return ""
  ps_befehl = r"""
        [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
        Add-Type -AssemblyName System.Runtime.WindowsRuntime
        $null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage, ContentType=WindowsRuntime]
        $null = [Windows.Storage.Streams.DataWriter, Windows.Storage, ContentType=WindowsRuntime]
        $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
        $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]

        function Await($WinRtTask, $ResultType) {
            $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0].MakeGenericMethod($ResultType)
            $netTask = $asTask.Invoke($null, @($WinRtTask))
            $netTask.Wait(-1) | Out-Null
            return $netTask.Result
        }

        $bytes = [Convert]::FromBase64String([Console]::In.ReadToEnd())
        $stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
        $writer = New-Object Windows.Storage.Streams.DataWriter($stream)
        $writer.WriteBytes($bytes)
        $null = Await ($writer.StoreAsync()) ([UInt32])
        $stream.Seek(0)
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        if ($null -eq $engine) { throw "Windows OCR ist nicht verfügbar." }
        $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $result.Lines | ForEach-Object { $_.Text }
        """
  prozess = subprocess.run(
      ["powershell", "-NoProfile", "-Command", ps_befehl],
      input=base64.b64encode(png_buffer.tobytes()).decode("ascii"),
      capture_output=True,
      text=True,
      encoding="utf-8",
      errors="replace",
      timeout=15,
  )
  if prozess.returncode != 0:
    raise RuntimeError("Die Windows-OCR konnte das Bild nicht auslesen.")
  return prozess.stdout or ""


@lru_cache(maxsize=1)
def _erzeuge_ziffern_referenzen() -> dict[str, list[np.ndarray]]:
  referenzen: dict[str, list[np.ndarray]] = {str(z): [] for z in range(1, 7)}
  fonts = (
      cv2.FONT_HERSHEY_SIMPLEX,
      cv2.FONT_HERSHEY_DUPLEX,
      cv2.FONT_HERSHEY_COMPLEX,
      cv2.FONT_HERSHEY_TRIPLEX,
  )
  for ziffer in range(1, 7):
    text = str(ziffer)
    for font in fonts:
      for dicke in (1, 2):
        canvas = np.zeros((80, 60), dtype=np.uint8)
        cv2.putText(canvas, text, (10, 60), font, 1.8, 255, dicke, cv2.LINE_AA)
        ys, xs = np.where(canvas > 0)
        if len(ys) > 0:
          referenzen[text].append(
              canvas[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
          )
  return referenzen


def erkenne_einzelnote(noten_bild_sw: np.ndarray) -> str | None:
  inv = cv2.bitwise_not(noten_bild_sw)
  ys, xs = np.where(inv > 0)
  if len(ys) == 0:
    return None

  crop = inv[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
  h, w = crop.shape

  if w > h * 1.15:
    return None

  num_labels, _, stats, _ = cv2.connectedComponentsWithStats(crop)
  if num_labels > 1:
    groesste = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, cw, ch, _ = stats[groesste]
    if cw > ch * 1.15:
      return None
    crop = crop[y : y + ch, x : x + cw]
    h, w = crop.shape

  if w < h * 0.42:
    return "1"

  referenzen = _erzeuge_ziffern_referenzen()
  beste_note = None
  bester_score = -1.0

  for ziffer, vorlagen in referenzen.items():
    for vorlage in vorlagen:
      skaliert = cv2.resize(
          crop,
          (vorlage.shape[1], vorlage.shape[0]),
          interpolation=cv2.INTER_AREA,
      )
      res = cv2.matchTemplate(skaliert, vorlage, cv2.TM_CCOEFF_NORMED)
      score = float(res[0][0])
      if score > bester_score:
        bester_score = score
        beste_note = ziffer

  return beste_note if bester_score > 0.35 else None


def zeugnis_auslesen(quelle: str | Path | bytes) -> list[dict[str, str | None]]:
  fach_bilder, noten_bilder, zeichen_hoehe = extrahiere_zeilen_schnipsel(quelle)
  if not fach_bilder:
    return []

  abstand_y = max(15, int(zeichen_hoehe * 1.2))
  rand = max(20, int(zeichen_hoehe * 1.5))
  max_w_fach = max(img.shape[1] for img in fach_bilder)
  gesamt_h_fach = sum(img.shape[0] + abstand_y for img in fach_bilder) + 2 * rand

  sammelbild_faecher = np.full(
      (gesamt_h_fach, max_w_fach + 2 * rand), 255, dtype=np.uint8
  )
  y_pos = rand
  for img in fach_bilder:
    ih, iw = img.shape
    sammelbild_faecher[y_pos : y_pos + ih, rand : rand + iw] = img
    y_pos += ih + abstand_y

  sammelbild_faecher = cv2.resize(
      sammelbild_faecher, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC
  )
  rohtext_faecher = _ocr_auf_sammelbild(sammelbild_faecher)
  faecher_zeilen = [z.strip() for z in rohtext_faecher.splitlines() if z.strip()]

  ergebnis: list[dict[str, str | None]] = []
  for idx, n_img in enumerate(noten_bilder):
    fach_roh = faecher_zeilen[idx] if idx < len(faecher_zeilen) else ""
    fach_sauber = re.sub(r"[\.\,\-\_\:\s]+$", "", fach_roh).strip()
    if fach_sauber:
      fach_sauber = fach_sauber[0].upper() + fach_sauber[1:]

    ergebnis.append({"fach": fach_sauber, "note": erkenne_einzelnote(n_img)})

  return ergebnis


def zeugnis_auslesen_json(quelle: str | Path | bytes) -> str:
  return json.dumps(zeugnis_auslesen(quelle), ensure_ascii=False)
