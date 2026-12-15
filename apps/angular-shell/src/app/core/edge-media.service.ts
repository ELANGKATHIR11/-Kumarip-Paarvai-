import {Injectable} from '@angular/core';

export interface EdgePhotoAnalysis {
  dataUrl: string;
  originalSizeKb: number;
  compressedSizeKb: number;
  width: number;
  height: number;
  blurScore: number;
  brightnessScore: number;
  isBlurry: boolean;
  isTooDark: boolean;
  passed: boolean;
}

@Injectable({providedIn: 'root'})
export class EdgeMediaService {
  /**
   * Computes real Laplacian variance sharpness and average luminance on a canvas,
   * then compresses user-captured photos to max 1024px WebP for low-bandwidth rural sync.
   */
  analyzeAndCompressImage(
    source: HTMLImageElement | HTMLCanvasElement,
    originalSizeKbHint: number
  ): EdgePhotoAnalysis {
    const srcW = source instanceof HTMLImageElement ? source.naturalWidth || source.width : source.width;
    const srcH = source instanceof HTMLImageElement ? source.naturalHeight || source.height : source.height;

    const maxDim = 1024;
    const ratio = Math.min(1, maxDim / Math.max(srcW || 1, srcH || 1));
    const width = Math.max(1, Math.round((srcW || 640) * ratio));
    const height = Math.max(1, Math.round((srcH || 480) * ratio));

    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      throw new Error('Canvas 2D context unavailable on this device.');
    }

    ctx.drawImage(source, 0, 0, width, height);

    const sampleCanvas = document.createElement('canvas');
    sampleCanvas.width = 160;
    sampleCanvas.height = 120;
    const sctx = sampleCanvas.getContext('2d');
    let blurScore = 0;
    let brightnessScore = 0;

    if (sctx) {
      sctx.drawImage(canvas, 0, 0, 160, 120);
      const {data} = sctx.getImageData(0, 0, 160, 120);
      const gray = new Float32Array(160 * 120);
      let lumSum = 0;

      for (let i = 0, p = 0; i < data.length; i += 4, p++) {
        const y = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
        gray[p] = y;
        lumSum += y;
      }

      brightnessScore = Math.round(lumSum / (160 * 120));

      let lapSum = 0;
      let lapSqSum = 0;
      let count = 0;
      for (let y = 1; y < 119; y++) {
        for (let x = 1; x < 159; x++) {
          const idx = y * 160 + x;
          const lap =
            gray[idx - 160] + gray[idx + 160] + gray[idx - 1] + gray[idx + 1] - 4 * gray[idx];
          lapSum += lap;
          lapSqSum += lap * lap;
          count++;
        }
      }
      const mean = lapSum / Math.max(1, count);
      blurScore = Math.round(lapSqSum / Math.max(1, count) - mean * mean);
    }

    let dataUrl = canvas.toDataURL('image/webp', 0.72);
    if (!dataUrl.startsWith('data:image/webp')) {
      dataUrl = canvas.toDataURL('image/jpeg', 0.72);
    }

    const compressedSizeKb = Math.max(1, Math.round((dataUrl.length * 0.75) / 1024));
    const isBlurry = blurScore < 65;
    const isTooDark = brightnessScore < 42;

    return {
      dataUrl,
      originalSizeKb: Math.max(1, originalSizeKbHint),
      compressedSizeKb,
      width,
      height,
      blurScore,
      brightnessScore,
      isBlurry,
      isTooDark,
      passed: !isBlurry && !isTooDark,
    };
  }

  async processImageFile(file: File): Promise<EdgePhotoAnalysis> {
    const objectUrl = URL.createObjectURL(file);
    try {
      const img = await this.loadImage(objectUrl);
      const originalKb = Math.max(1, Math.round(file.size / 1024));
      return this.analyzeAndCompressImage(img, originalKb);
    } finally {
      URL.revokeObjectURL(objectUrl);
    }
  }

  private loadImage(src: string): Promise<HTMLImageElement> {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = (err) => reject(err);
      img.src = src;
    });
  }
}
