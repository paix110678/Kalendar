import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiService } from '../../../services/api.service';
import { ToastService } from '../../../services/toast.service';
import { ErrorReportDialogComponent } from './error-report-dialog.component';

describe('ErrorReportDialogComponent', () => {
  afterEach(() => vi.restoreAllMocks());

  it('ignoriert verspätete Bildfehler nach Austausch und Schließen', async () => {
    const images: HTMLImageElement[] = [];
    vi.spyOn(window, 'Image').mockImplementation(function () {
      const image = document.createElement('img');
      images.push(image);
      return image;
    });
    await TestBed.configureTestingModule({
      imports: [ErrorReportDialogComponent],
      providers: [
        { provide: ApiService, useValue: {} },
        { provide: ToastService, useValue: {} },
      ],
    }).overrideComponent(ErrorReportDialogComponent, { set: { template: '' } }).compileComponents();
    const fixture = TestBed.createComponent(ErrorReportDialogComponent);
    fixture.componentRef.setInput('screenshotDataUrl', 'data:image/jpeg;base64,first');
    fixture.detectChanges();
    const first = images[0];
    const oldError = first.onerror;

    fixture.componentRef.setInput('screenshotDataUrl', 'data:image/jpeg;base64,second');
    fixture.detectChanges();
    expect(first.onerror).toBeNull();
    oldError?.call(first, new Event('error'));
    expect(fixture.componentInstance.screenshotError).toBe('');

    const second = images[1];
    const lateError = second.onerror;
    fixture.destroy();
    expect(second.onerror).toBeNull();
    lateError?.call(second, new Event('error'));
    expect(fixture.componentInstance.screenshotError).toBe('');
  });

  it('bricht das Senden beim Schließen der Komponente ab', async () => {
    const response = new Subject<void>();
    await TestBed.configureTestingModule({
      imports: [ErrorReportDialogComponent],
      providers: [
        { provide: ApiService, useValue: { submitErrorReport: () => response } },
        { provide: ToastService, useValue: {} },
      ],
    }).overrideComponent(ErrorReportDialogComponent, { set: { template: '' } }).compileComponents();
    const fixture = TestBed.createComponent(ErrorReportDialogComponent);
    fixture.detectChanges();
    fixture.componentInstance.description = 'Ein Fehlerbericht';
    fixture.componentInstance.submit();
    expect(response.observed).toBe(true);
    fixture.destroy();
    expect(response.observed).toBe(false);
  });
});
