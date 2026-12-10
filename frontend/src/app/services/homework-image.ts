const MAX_SOURCE_BYTES = 20 * 1024 * 1024;
const MAX_SOURCE_PIXELS = 30_000_000;
const MAX_IMAGE_SIDE = 1600;
const MAX_OUTPUT_BYTES = 8 * 1024 * 1024;

export async function compressHomeworkPhoto(
  source: File, maxSide = MAX_IMAGE_SIDE, maxBytes = MAX_OUTPUT_BYTES, quality = 0.82,
): Promise<File> {
  if (!Number.isInteger(maxSide) || maxSide < 1) throw new Error('Ungültige Bildgröße.');
  if (!Number.isInteger(maxBytes) || maxBytes < 1) throw new Error('Ungültige Dateigröße.');
  if (!Number.isFinite(quality) || quality <= 0 || quality > 1) throw new Error('Ungültige Bildqualität.');
  if (!['image/jpeg', 'image/png'].includes(source.type)) {
    throw new Error('Bitte ein JPEG- oder PNG-Foto auswählen.');
  }
  if (source.size > MAX_SOURCE_BYTES) {
    throw new Error('Das ausgewählte Foto ist zu groß. Bitte wähle ein kleineres Bild.');
  }

  let drawable: CanvasImageSource;
  let bitmap: ImageBitmap | null = null;
  let objectUrl: string | null = null;
  try {
    if (typeof createImageBitmap === 'function') {
      bitmap = await createImageBitmap(source);
      drawable = bitmap;
    } else {
      objectUrl = URL.createObjectURL(source);
      const image = new Image();
      image.src = objectUrl;
      await image.decode();
      drawable = image;
    }

    const width = 'width' in drawable ? drawable.width : 0;
    const height = 'height' in drawable ? drawable.height : 0;
    if (!width || !height || width * height > MAX_SOURCE_PIXELS) {
      throw new Error('Die Auflösung des Fotos ist zu hoch. Bitte wähle ein kleineres Bild.');
    }
    const scale = Math.min(1, maxSide / Math.max(width, height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    const context = canvas.getContext('2d');
    if (!context) throw new Error('Das Foto kann auf diesem Gerät nicht verarbeitet werden.');
    context.fillStyle = '#fff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(drawable, 0, 0, canvas.width, canvas.height);

    const blob = await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob((result) => {
        if (result) resolve(result);
        else reject(new Error('Das Foto konnte nicht verkleinert werden.'));
      }, 'image/jpeg', quality);
    });
    if (blob.size > maxBytes) {
      throw new Error('Das verkleinerte Foto ist größer als das erlaubte Uploadlimit. Bitte wähle ein kleineres Bild.');
    }
    const name = source.name.replace(/\.[^.]+$/, '') || 'aufgabe';
    return new File([blob], `${name}.jpg`, { type: 'image/jpeg', lastModified: Date.now() });
  } catch (error) {
    if (error instanceof Error) throw error;
    throw new Error('Das Foto konnte nicht gelesen werden.');
  } finally {
    bitmap?.close();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  }
}
