import { afterEach, describe, expect, it, vi } from 'vitest';
import { compressHomeworkPhoto } from './homework-image';

describe('compressHomeworkPhoto', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('scales a landscape image to a 1600px longest edge and returns JPEG', async () => {
    const close = vi.fn();
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({
      width: 4000,
      height: 2000,
      close,
    }));
    const context = {
      fillStyle: '',
      fillRect: vi.fn(),
      drawImage: vi.fn(),
    } as unknown as CanvasRenderingContext2D;
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(context);
    let dimensions = [0, 0];
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(
      function (this: HTMLCanvasElement, callback: BlobCallback) {
        dimensions = [this.width, this.height];
        callback(new Blob(['compressed'], { type: 'image/jpeg' }));
      },
    );

    const result = await compressHomeworkPhoto(new File(['photo'], 'worksheet.png', { type: 'image/png' }));

    expect(dimensions).toEqual([1600, 800]);
    expect(result.type).toBe('image/jpeg');
    expect(result.name).toBe('worksheet.jpg');
    expect(close).toHaveBeenCalledOnce();
  });

  it('rejects unsupported image types before decoding', async () => {
    const decode = vi.fn();
    vi.stubGlobal('createImageBitmap', decode);
    await expect(compressHomeworkPhoto(new File(['file'], 'worksheet.gif', { type: 'image/gif' })))
      .rejects.toThrow('JPEG- oder PNG-Foto');
    expect(decode).not.toHaveBeenCalled();
  });

  it.each([
    [4000, 2000, 896, 448],
    [2000, 4000, 448, 896],
  ])('limits vocabulary photo %s × %s to 896 pixels', async (width, height, expectedWidth, expectedHeight) => {
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({ width, height, close: vi.fn() }));
    const fillRect = vi.fn();
    const drawImage = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      { fillRect, drawImage } as unknown as CanvasRenderingContext2D,
    );
    let dimensions = [0, 0];
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(
      function (this: HTMLCanvasElement, callback: BlobCallback) {
        dimensions = [this.width, this.height];
        callback(new Blob(['photo'], { type: 'image/jpeg' }));
      },
    );
    await compressHomeworkPhoto(new File(['photo'], 'solution.png', { type: 'image/png' }), 896);
    expect(dimensions).toEqual([expectedWidth, expectedHeight]);
  });

  it('rejects compressed output that exceeds the selected upload limit', async () => {
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({ width: 100, height: 100, close: vi.fn() }));
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      { fillRect: vi.fn(), drawImage: vi.fn() } as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((callback) => {
      callback(new Blob(['compressed'], { type: 'image/jpeg' }));
    });

    await expect(compressHomeworkPhoto(
      new File(['photo'], 'solution.jpg', { type: 'image/jpeg' }), 896, 4,
    )).rejects.toThrow('erlaubte Uploadlimit');
  });
});
