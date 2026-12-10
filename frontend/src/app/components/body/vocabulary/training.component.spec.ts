import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject, of, throwError } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { TrainingAttempt, VocabularyService } from '../../../services/vocabulary.service';
import { VocabularyTrainingComponent } from './training.component';

describe('VocabularyTrainingComponent', () => {
  const draft: TrainingAttempt = {
    id: 8, test_id: 4, language: 'Englisch', state: 'draft', version: 1, completed_date: null,
    items: Array.from({ length: 5 }, (_, i) => ({ position: i + 1, question: `Wort ${i + 1}` })),
  };
  const review: TrainingAttempt = {
    ...draft, state: 'review', version: 2,
    items: draft.items.map((item) => ({ ...item, solution: `word ${item.position}` })),
  };
  let fixture: ComponentFixture<VocabularyTrainingComponent>;
  let changes: Subject<void>;
  let service: {
    tests: ReturnType<typeof vi.fn>; progress: ReturnType<typeof vi.fn>; createTest: ReturnType<typeof vi.fn>;
    attempt: ReturnType<typeof vi.fn>; revealAttempt: ReturnType<typeof vi.fn>;
    completeAttempt: ReturnType<typeof vi.fn>; correctAttempt: ReturnType<typeof vi.fn>; repeatTest: ReturnType<typeof vi.fn>;
    cancelAttempt: ReturnType<typeof vi.fn>; evaluatePhoto: ReturnType<typeof vi.fn>;
    photoEvaluationJob: ReturnType<typeof vi.fn>; photo: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    changes = new Subject<void>();
    service = {
      tests: vi.fn(() => of([])), createTest: vi.fn(() => of(draft)),
      progress: vi.fn(() => of({ focus: null, items: [], level: 5, teacher_name: 'Standard-Lehrer' })),
      attempt: vi.fn(() => of(draft)), revealAttempt: vi.fn(() => of(review)),
      completeAttempt: vi.fn(() => of({ ...review, state: 'completed', version: 3 })),
      correctAttempt: vi.fn(),
      repeatTest: vi.fn(() => of(draft)), cancelAttempt: vi.fn(() => of(undefined)),
      evaluatePhoto: vi.fn(() => of({ job_id: 'photo-job', status: 'queued' })),
      photoEvaluationJob: vi.fn(() => of({ job_id: 'photo-job', status: 'complete' })),
      photo: vi.fn(() => of(new Blob(['photo'], { type: 'image/jpeg' }))),
    };
    await TestBed.configureTestingModule({
      imports: [VocabularyTrainingComponent],
      providers: [
        { provide: VocabularyService, useValue: service },
        { provide: SessionBoundaryService, useValue: { changes$: changes } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(VocabularyTrainingComponent);
    fixture.componentRef.setInput('profileId', 10);
    fixture.componentRef.setInput('language', 'Englisch');
    fixture.detectChanges();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('only reveals answers after the paper round and requires five ratings', () => {
    const component = fixture.componentInstance;
    component.start();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Wort 1');
    expect(fixture.nativeElement.textContent).not.toContain('word 1');
    component.reveal();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('word 1');
    component.rate(1, 'korrekt');
    component.complete();
    expect(service.completeAttempt).not.toHaveBeenCalled();
    for (let i = 2; i <= 5; i++) component.rate(i, 'fast');
    component.complete();
    expect(service.completeAttempt).toHaveBeenCalledWith(
      10, 8, 2, expect.any(String),
      [{ position: 1, status: 'korrekt' }, ...[2, 3, 4, 5].map((position) => ({ position, status: 'fast' }))],
    );
    expect(component.attempt?.state).toBe('completed');
  });

  it('keeps the completion command for a retry after a network error', () => {
    service.completeAttempt.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 0 })));
    const component = fixture.componentInstance;
    component.start();
    component.reveal();
    for (let i = 1; i <= 5; i++) component.rate(i, 'korrekt');
    component.complete();
    expect(component.error).toContain('nicht abgeschlossen');
    component.complete();
    expect(service.completeAttempt.mock.calls[0][3]).toBe(service.completeAttempt.mock.calls[1][3]);
  });

  it('marks a correction and reuses its command after a network error', () => {
    const completed: TrainingAttempt = {
      ...review, state: 'completed', version: 3,
      items: review.items.map((item) => ({ ...item, status: item.position === 1 ? 'falsch' : 'korrekt' })),
    };
    const corrected: TrainingAttempt = {
      ...completed, version: 4, items: completed.items.map((item) => item.position === 1
        ? { ...item, status: 'korrekt', correction: { original_status: 'falsch', corrected_at: '', account_id: 1 } }
        : item),
    };
    service.attempt.mockReturnValueOnce(of(completed));
    service.correctAttempt.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 0 })))
      .mockReturnValueOnce(of(corrected));
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const component = fixture.componentInstance;
    component.open(8);
    component.correct(1);
    expect(component.error).toContain('Korrektur');
    component.correct(1);
    expect(service.correctAttempt.mock.calls[0][3]).toBe(service.correctAttempt.mock.calls[1][3]);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Nachträglich richtiggestellt');
    expect(fixture.nativeElement.textContent).toContain('vorher: Falsch');
  });

  it('preserves server errors and uses server repeat eligibility', () => {
    service.createTest.mockReturnValueOnce(throwError(() => new HttpErrorResponse({
      status: 409, error: { detail: 'Es sind nur 4 Wörter fällig.' },
    })));
    const component = fixture.componentInstance;
    component.start();
    expect(component.error).toContain('nur 4');
    component.repeat({ id: 4, language: 'Englisch', attempt_id: 8, state: 'completed',
      version: 3, completed_date: '2026-12-08', can_repeat: false });
    expect(service.repeatTest).not.toHaveBeenCalled();
    component.repeat({ id: 4, language: 'Englisch', attempt_id: 8, state: 'completed',
      version: 3, completed_date: '2026-12-08', can_repeat: true });
    expect(service.repeatTest).toHaveBeenCalledWith(10, 4);
  });

  it('ignores stale requests after changing profile or session', () => {
    const pending = new Subject<TrainingAttempt>();
    service.createTest.mockReturnValueOnce(pending);
    const component = fixture.componentInstance;
    component.start();
    fixture.componentRef.setInput('profileId', 11);
    fixture.detectChanges();
    pending.next(draft);
    expect(component.attempt).toBeNull();
    expect(service.tests).toHaveBeenLastCalledWith(11, 'Englisch');
    component.start();
    changes.next();
    expect(component.attempt).toBeNull();
    expect(component.history).toEqual([]);
  });

  it('resumes an open attempt and cancels only with confirmation', () => {
    service.tests.mockReturnValueOnce(of([{ id: 4, language: 'Englisch', attempt_id: 8,
      state: 'draft', version: 1, completed_date: null, can_repeat: false }]));
    fixture.componentInstance.loadHistory(true);
    expect(service.attempt).toHaveBeenCalledWith(10, 8);
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    fixture.componentInstance.cancel();
    expect(service.cancelAttempt).not.toHaveBeenCalled();
    fixture.componentInstance.cancel();
    expect(service.cancelAttempt).toHaveBeenCalledWith(10, 8, 1);
    confirm.mockRestore();
  });

  it('only keeps the preview locally and revokes it on session change', async () => {
    const create = vi.fn(() => 'blob:preview');
    const revoke = vi.fn();
    const OriginalURL = URL;
    vi.stubGlobal('URL', Object.assign(class extends OriginalURL {}, { createObjectURL: create, revokeObjectURL: revoke }));
    const photo = new File(['photo'], 'solution.jpg', { type: 'image/jpeg' });
    const decode = vi.fn().mockResolvedValue({ width: 1000, height: 500, close: vi.fn() });
    vi.stubGlobal('createImageBitmap', decode);
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      { fillRect: vi.fn(), drawImage: vi.fn() } as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((callback) => {
      callback(new Blob(['photo'], { type: 'image/jpeg' }));
    });
    const input = document.createElement('input');
    Object.defineProperty(input, 'files', { value: [photo] });
    const event = new Event('change');
    input.addEventListener('change', () => { void fixture.componentInstance.readPhoto(event); });
    input.dispatchEvent(event);
    await fixture.whenStable();
    expect(decode).toHaveBeenCalledWith(photo);
    expect(fixture.componentInstance.photoUrl).toBe('blob:preview');
    changes.next();
    expect(revoke).toHaveBeenCalledWith('blob:preview');
    expect(fixture.componentInstance.photoUrl).toBeNull();
  });

  it('does not restore a photo whose preparation finishes after a session change', async () => {
    let finish!: (bitmap: { width: number; height: number; close: () => void }) => void;
    const pending = new Promise<{ width: number; height: number; close: () => void }>((resolve) => { finish = resolve; });
    vi.stubGlobal('createImageBitmap', vi.fn().mockReturnValue(pending));
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      { fillRect: vi.fn(), drawImage: vi.fn() } as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((callback) => {
      callback(new Blob(['photo'], { type: 'image/jpeg' }));
    });
    const create = vi.fn(() => 'blob:late');
    const OriginalURL = URL;
    vi.stubGlobal('URL', Object.assign(class extends OriginalURL {}, { createObjectURL: create, revokeObjectURL: vi.fn() }));
    const input = document.createElement('input');
    const photo = new File(['photo'], 'solution.jpg', { type: 'image/jpeg' });
    Object.defineProperty(input, 'files', { value: [photo] });
    const event = new Event('change');
    input.addEventListener('change', () => { void fixture.componentInstance.readPhoto(event); });
    input.dispatchEvent(event);
    changes.next();
    finish({ width: 1000, height: 500, close: vi.fn() });
    await pending;
    await fixture.whenStable();
    expect(create).not.toHaveBeenCalled();
    expect(fixture.componentInstance.photoUrl).toBeNull();
  });

  it('polls photo evaluation status and presents the completed suggestions for review', async () => {
    const component = fixture.componentInstance;
    fixture.componentRef.setInput('isAdult', true);
    fixture.detectChanges();
    component.start();
    service.photoEvaluationJob
      .mockReturnValueOnce(of({ job_id: 'photo-job', status: 'queued' }))
      .mockReturnValueOnce(of({ job_id: 'photo-job', status: 'processing' }))
      .mockReturnValueOnce(of({ job_id: 'photo-job', status: 'complete' }));
    const feedback: NonNullable<TrainingAttempt['feedback']> = {
      items: Array.from({ length: 5 }, (_, i) => ({
        position: i + 1, recognized: `word ${i + 1}`, status: 'korrekt',
        comment: 'Gut', categories: [], explanation: '', mnemonic: '',
      })),
      handwriting: { stars: 4, tip: 'Weiter so' }, image_notice: 'nicht_beurteilbar', focus_rule: '',
    };
    service.attempt.mockReturnValueOnce(of({ ...review, feedback }));
    const revoke = vi.fn();
    const OriginalURL = URL;
    vi.stubGlobal('URL', Object.assign(class extends OriginalURL {}, {
      createObjectURL: vi.fn().mockReturnValueOnce('blob:preview').mockReturnValueOnce('blob:stored'),
      revokeObjectURL: revoke,
    }));
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({ width: 100, height: 100, close: vi.fn() }));
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      { fillRect: vi.fn(), drawImage: vi.fn() } as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((callback) => {
      callback(new Blob(['photo'], { type: 'image/jpeg' }));
    });

    const input = document.createElement('input');
    Object.defineProperty(input, 'files', { value: [new File(['photo'], 'solution.jpg', { type: 'image/jpeg' })] });
    const event = new Event('change');
    input.addEventListener('change', () => { void component.readPhoto(event); });
    input.dispatchEvent(event);
    await fixture.whenStable();
    expect(service.evaluatePhoto).not.toHaveBeenCalled();
    vi.useFakeTimers();
    component.evaluatePhoto();
    expect(service.evaluatePhoto).toHaveBeenCalledWith(10, 8, 1, expect.any(File));
    expect(service.photoEvaluationJob).toHaveBeenCalledWith(10, 8, 'photo-job');
    expect(component.message).toContain('wartet');
    await vi.advanceTimersByTimeAsync(2000);
    expect(component.message).toContain('KI wertet das Foto aus');
    await vi.advanceTimersByTimeAsync(2000);
    expect(component.attempt?.state).toBe('review');
    expect(component.ratings[1]).toBe('korrekt');
    expect(service.completeAttempt).not.toHaveBeenCalled();
    component.rate(1, 'falsch');
    component.complete();
    expect(service.completeAttempt.mock.calls[0][4][0]).toEqual({ position: 1, status: 'falsch' });
    component.showStoredPhoto();
    expect(component.storedPhotoUrl).toBe('blob:stored');
    changes.next();
    expect(revoke).toHaveBeenCalledWith('blob:stored');
    expect(component.storedPhotoUrl).toBeNull();
  });

  it('shows upload status until the 202 response arrives, then starts polling', async () => {
    const component = fixture.componentInstance;
    component.start();
    const acceptance = new Subject<{ job_id: string; status: 'queued' }>();
    const status = new Subject<{ job_id: string; status: 'queued' }>();
    service.evaluatePhoto.mockReturnValueOnce(acceptance);
    service.photoEvaluationJob.mockReturnValueOnce(status);
    vi.stubGlobal('createImageBitmap', vi.fn().mockResolvedValue({ width: 100, height: 100, close: vi.fn() }));
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      { fillRect: vi.fn(), drawImage: vi.fn() } as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((callback) => {
      callback(new Blob(['photo'], { type: 'image/jpeg' }));
    });
    const input = document.createElement('input');
    Object.defineProperty(input, 'files', { value: [new File(['photo'], 'solution.jpg', { type: 'image/jpeg' })] });
    const event = new Event('change');
    input.addEventListener('change', () => { void component.readPhoto(event); });
    input.dispatchEvent(event);
    await fixture.whenStable();

    component.evaluatePhoto();
    expect(component.message).toContain('hochgeladen');
    expect(service.photoEvaluationJob).not.toHaveBeenCalled();

    acceptance.next({ job_id: 'photo-job', status: 'queued' });
    expect(service.photoEvaluationJob).toHaveBeenCalledWith(10, 8, 'photo-job');
    expect(component.message).toContain('hochgeladen');
    status.next({ job_id: 'photo-job', status: 'queued' });
    expect(component.message).toContain('wartet');
    acceptance.complete();
    status.complete();
  });

  it('does not show an old photo if another attempt is opened while it loads', () => {
    const pending = new Subject<Blob>();
    service.photo.mockReturnValueOnce(pending);
    fixture.componentRef.setInput('isAdult', true);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    component.start();
    component.showStoredPhoto();
    service.attempt.mockReturnValueOnce(of({ ...review, id: 9 }));
    component.open(9);
    pending.next(new Blob(['old photo'], { type: 'image/jpeg' }));
    expect(component.storedPhotoUrl).toBeNull();
  });

  it('shows focus and lets the learner change suggested categories before finishing', () => {
    const component = fixture.componentInstance;
    service.progress.mockReturnValueOnce(of({
      focus: 'akzente', items: [{ category: 'akzente', score: 4, state: 'active' }],
      level: 6, teacher_name: 'Coach',
    }));
    component.loadProgress();
    component.start();
    const feedback: NonNullable<TrainingAttempt['feedback']> = {
      items: review.items.map((item) => ({
        position: item.position, recognized: 'word',
        status: item.position === 1 ? 'falsch' : 'korrekt',
        categories: item.position === 1 ? ['akzente', 'endungen'] : [],
        comment: '', explanation: '', mnemonic: '',
      })),
      handwriting: { stars: null, tip: '' }, image_notice: 'nicht_beurteilbar', focus_rule: '',
    };
    service.revealAttempt.mockReturnValueOnce(of({ ...review, feedback, focus_category: 'akzente', focus_positions: [1] }));
    component.reveal();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Schwerpunkt dieser Übung: Akzente');
    expect(fixture.nativeElement.textContent).toContain('Lernniveau mit Coach: 6/10');
    expect(fixture.nativeElement.textContent).toContain('Wird gezielt geübt');
    expect(component.selectedCategories[1]).toEqual(['akzente', 'endungen']);
    const checkboxes = fixture.nativeElement.querySelectorAll('.item input[type="checkbox"]') as NodeListOf<HTMLInputElement>;
    expect(checkboxes.length).toBe(7);
    expect(checkboxes[2].disabled).toBe(true);
    component.toggleCategory(1, 'endungen', false);
    component.toggleCategory(1, 'artikel', true);
    component.complete();
    expect(service.completeAttempt.mock.calls[0][4][0]).toEqual({
      position: 1, status: 'falsch', categories: ['akzente', 'artikel'],
    });
  });

  it('drops old progress responses after a profile change', () => {
    const pending = new Subject<{ focus: 'akzente'; items: []; level: number; teacher_name: string }>();
    service.progress.mockReturnValueOnce(pending);
    fixture.componentInstance.loadProgress();
    fixture.componentRef.setInput('profileId', 11);
    fixture.detectChanges();
    pending.next({ focus: 'akzente', items: [], level: 5, teacher_name: 'Coach' });
    expect(fixture.componentInstance.progress?.focus).toBeNull();
    expect(service.progress).toHaveBeenLastCalledWith(11, 'Englisch');
  });

  it('refreshes the level when the teacher changes without discarding the open exercise', () => {
    const component = fixture.componentInstance;
    component.start();
    service.progress.mockReturnValueOnce(of({ focus: null, items: [], level: 7, teacher_name: 'Coach' }));
    fixture.componentRef.setInput('teacherId', 2);
    fixture.detectChanges();
    expect(component.attempt?.id).toBe(8);
    expect(fixture.nativeElement.textContent).toContain('Lernniveau mit Coach: 7/10');
  });
});
