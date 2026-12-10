import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, Input, OnChanges, SimpleChanges, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { EMPTY, Observable, Subject, TimeoutError, expand, switchMap, takeUntil, tap, timeout, timer } from 'rxjs';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { compressHomeworkPhoto } from '../../../services/homework-image';
import {
  PhotoEvaluationJob, TrainingAttempt, TrainingResult, TrainingSummary, VocabularyCategory, VocabularyProgress,
  VocabularyService,
} from '../../../services/vocabulary.service';

@Component({
  selector: 'app-vocabulary-training',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './training.component.html',
  styleUrl: './training.component.css',
})
export class VocabularyTrainingComponent implements OnChanges {
  @Input({ required: true }) profileId!: number;
  @Input({ required: true }) language!: string;
  @Input() isAdult = false;
  @Input() teacherId: number | null | undefined;

  private readonly service = inject(VocabularyService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly contextChanged = new Subject<void>();
  private commandId: string | null = null;
  private correctionCommand: { attempt: number; version: number; position: number; id: string } | null = null;
  private photoVersion = 0;
  private storedPhotoVersion = 0;
  private progressVersion = 0;
  photoUrl: string | null = null;
  private photoFile: File | null = null;
  storedPhotoUrl: string | null = null;
  storedPhotoLoading = false;
  photoLoading = false;
  photoError = '';
  history: TrainingSummary[] = [];
  attempt: TrainingAttempt | null = null;
  ratings: Record<number, TrainingResult | undefined> = {};
  selectedCategories: Record<number, VocabularyCategory[]> = {};
  progress: VocabularyProgress | null = null;
  progressError = '';
  progressLoading = false;
  loading = false;
  busy = false;
  historyLoaded = false;
  error = '';
  message = '';
  readonly options: { value: TrainingResult; label: string }[] = [
    { value: 'korrekt', label: 'Richtig' },
    { value: 'fast', label: 'Fast richtig' },
    { value: 'falsch', label: 'Falsch' },
    { value: 'nicht_beurteilbar', label: 'Nicht bewertet' },
  ];
  readonly categories: { value: VocabularyCategory; label: string }[] = [
    { value: 'akzente', label: 'Akzente' },
    { value: 'doppelkonsonanten', label: 'Doppelkonsonanten' },
    { value: 'artikel', label: 'Artikel' },
    { value: 'endungen', label: 'Endungen' },
    { value: 'rechtschreibung', label: 'Rechtschreibung' },
    { value: 'wortbedeutung', label: 'Wortbedeutung' },
    { value: 'sonstiges', label: 'Sonstiges' },
  ];

  constructor() {
    inject(SessionBoundaryService).changes$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => this.clear());
    this.destroyRef.onDestroy(() => {
      this.contextChanged.next();
      this.contextChanged.complete();
      this.removePhoto();
      this.removeStoredPhoto();
    });
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['profileId'] || changes['language'] || changes['isAdult']) {
      this.clear();
      if (this.profileId && this.language) {
        this.loadHistory(true);
        this.loadProgress();
      }
    } else if (changes['teacherId'] && this.profileId && this.language) {
      this.loadProgress();
    }
  }

  private clear(): void {
    this.contextChanged.next();
    this.removePhoto();
    this.removeStoredPhoto();
    this.progressVersion++;
    this.history = [];
    this.attempt = null;
    this.ratings = {};
    this.selectedCategories = {};
    this.progress = null;
    this.progressError = '';
    this.progressLoading = false;
    this.commandId = null;
    this.correctionCommand = null;
    this.loading = this.busy = this.historyLoaded = false;
    this.error = this.message = '';
  }

  loadProgress(): void {
    const version = ++this.progressVersion;
    this.progress = null;
    this.progressLoading = true;
    this.progressError = '';
    this.service.progress(this.profileId, this.language).pipe(
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (progress) => {
        if (version !== this.progressVersion) return;
        this.progress = progress;
        this.progressLoading = false;
      },
      error: (error) => {
        if (version !== this.progressVersion) return;
        this.progress = null;
        this.progressLoading = false;
        this.progressError = this.errorText(error, 'Der Lernstand konnte nicht geladen werden.');
      },
    });
  }

  loadHistory(resume = false): void {
    if (this.loading) return;
    this.loading = true;
    this.service.tests(this.profileId, this.language).pipe(
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (history) => {
        this.history = history;
        this.loading = false;
        this.historyLoaded = true;
        const open = history.find((item) => item.state === 'draft' || item.state === 'review');
        if (resume && open) this.open(open.attempt_id);
      },
      error: (error) => { this.loading = false; this.error = this.errorText(error, 'Übungen konnten nicht geladen werden.'); },
    });
  }

  get hasOpen(): boolean {
    return this.history.some((item) => item.state === 'draft' || item.state === 'review')
      || this.attempt?.state === 'draft' || this.attempt?.state === 'review';
  }

  start(): void {
    if (this.busy || this.loading || this.hasOpen) return;
    this.run(this.service.createTest(this.profileId, this.language), 'Übung konnte nicht gestartet werden.');
  }

  open(attemptId: number): void {
    if (this.busy || this.loading) return;
    this.run(this.service.attempt(this.profileId, attemptId), 'Übung konnte nicht geladen werden.', false);
  }

  repeat(test: TrainingSummary): void {
    if (this.busy || this.loading || !test.can_repeat || this.hasOpen) return;
    this.run(this.service.repeatTest(this.profileId, test.id), 'Übung konnte nicht wiederholt werden.');
  }

  reveal(): void {
    if (!this.attempt || this.attempt.state !== 'draft' || this.busy || this.loading) return;
    this.run(
      this.service.revealAttempt(this.profileId, this.attempt.id, this.attempt.version),
      'Lösungen konnten nicht angezeigt werden.',
    );
  }

  rate(position: number, status: TrainingResult): void {
    if (this.busy) return;
    this.ratings[position] = status;
    this.commandId = null;
  }

  toggleCategory(position: number, category: VocabularyCategory, checked: boolean): void {
    if (this.busy) return;
    const selected = this.selectedCategories[position] ?? [];
    if (checked && !selected.includes(category) && selected.length < 2) {
      this.selectedCategories[position] = [...selected, category];
    } else if (!checked) {
      this.selectedCategories[position] = selected.filter((item) => item !== category);
    }
    this.commandId = null;
  }

  categoryLabel(category: VocabularyCategory): string {
    return this.categories.find((item) => item.value === category)?.label ?? category;
  }

  get canComplete(): boolean {
    return this.attempt?.state === 'review' && this.attempt.items.every((item) => !!this.ratings[item.position]);
  }

  complete(): void {
    if (!this.attempt || !this.canComplete || this.busy || this.loading) return;
    const results = this.attempt.items.map((item) => {
      const status = this.ratings[item.position];
      if (!status) throw new Error('Bewertung fehlt.');
      const categories = this.selectedCategories[item.position] ?? [];
      return status !== 'korrekt' && status !== 'nicht_beurteilbar' && categories.length
        ? { position: item.position, status, categories }
        : { position: item.position, status };
    });
    this.commandId ??= crypto.randomUUID();
    this.run(
      this.service.completeAttempt(this.profileId, this.attempt.id, this.attempt.version, this.commandId, results),
      'Übung konnte nicht abgeschlossen werden.',
    );
  }

  correct(position: number): void {
    if (!this.attempt || this.attempt.state !== 'completed' || this.busy || this.loading) return;
    const item = this.attempt.items.find((entry) => entry.position === position);
    if (!item || !item.status || item.status === 'korrekt') return;
    if (!window.confirm('War deine Antwort richtig? Die Korrektur wird im Verlauf vermerkt.')) return;
    if (!this.correctionCommand || this.correctionCommand.attempt !== this.attempt.id
        || this.correctionCommand.version !== this.attempt.version || this.correctionCommand.position !== position) {
      this.correctionCommand = {
        attempt: this.attempt.id, version: this.attempt.version, position, id: crypto.randomUUID(),
      };
    }
    this.run(
      this.service.correctAttempt(this.profileId, this.attempt.id, this.attempt.version, this.correctionCommand.id, position),
      'Die Korrektur konnte nicht gespeichert werden.',
      true,
      'Korrektur gespeichert.',
    );
  }

  cancel(): void {
    if (!this.attempt || this.busy || this.loading || !window.confirm('Diese Übung abbrechen? Die Bewertungen werden nicht gespeichert.')) return;
    this.busy = true;
    this.error = this.message = '';
    this.service.cancelAttempt(this.profileId, this.attempt.id, this.attempt.version).pipe(
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: () => { this.busy = false; this.attempt = null; this.ratings = {}; this.selectedCategories = {}; this.removePhoto(); this.removeStoredPhoto(); this.message = 'Übung abgebrochen.'; this.loadHistory(); },
      error: (error) => { this.busy = false; this.error = this.errorText(error, 'Übung konnte nicht abgebrochen werden.'); },
    });
  }

  label(status: TrainingResult | undefined): string {
    return this.options.find((item) => item.value === status)?.label ?? '';
  }

  async readPhoto(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const source = input.files?.[0];
    input.value = '';
    if (!source) return;
    this.removePhoto();
    const version = this.photoVersion;
    this.photoLoading = true;
    try {
      const photo = await compressHomeworkPhoto(source, 896, 2 * 1024 * 1024);
      if (version !== this.photoVersion) return;
      this.photoFile = photo;
      this.photoUrl = URL.createObjectURL(photo);
    } catch (error) {
      if (version === this.photoVersion) {
        this.photoError = error instanceof Error ? error.message : 'Das Foto konnte nicht verarbeitet werden.';
      }
    } finally {
      if (version === this.photoVersion) this.photoLoading = false;
    }
  }

  removePhoto(): void {
    this.photoVersion++;
    if (this.photoUrl) URL.revokeObjectURL(this.photoUrl);
    this.photoUrl = null;
    this.photoFile = null;
    this.photoLoading = false;
    this.photoError = '';
  }

  evaluatePhoto(): void {
    if (!this.attempt || this.attempt.state !== 'draft' || !this.photoFile || this.busy || this.loading) return;
    const attemptId = this.attempt.id;
    this.busy = true;
    this.error = '';
    this.message = 'Das Foto wird hochgeladen …';
    this.service.evaluatePhoto(this.profileId, attemptId, this.attempt.version, this.photoFile).pipe(
      timeout({ first: 110_000 }),
      tap(() => { this.message = 'Foto hochgeladen. Die Auswertung wird eingereiht …'; }),
      switchMap(({ job_id }) => this.monitorPhotoEvaluation(attemptId, job_id)),
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (job) => {
        if (job.status === 'queued') this.message = 'Das Foto wartet auf die lokale KI.';
        if (job.status === 'processing') this.message = 'Die lokale KI wertet das Foto aus. Das kann etwas dauern.';
        if (job.status === 'complete') {
          this.busy = false;
          this.run(this.service.attempt(this.profileId, attemptId), 'Die Bewertung konnte nicht geladen werden.');
        }
        if (job.status === 'error') {
          this.busy = false;
          this.message = '';
          this.error = job.error || 'Das Foto konnte nicht ausgewertet werden. Bitte versuche es erneut oder bewerte selbst.';
        }
      },
      error: (error) => {
        this.busy = false;
        this.message = '';
        this.error = error instanceof TimeoutError
          ? 'Der Server hat den Foto-Upload oder Status nicht rechtzeitig beantwortet. Bitte prüfe die Verbindung und versuche es erneut.'
          : this.errorText(error, 'Das Foto konnte nicht ausgewertet werden.');
      },
    });
  }

  private monitorPhotoEvaluation(attemptId: number, jobId: string): Observable<PhotoEvaluationJob> {
    const poll = () => this.service.photoEvaluationJob(this.profileId, attemptId, jobId).pipe(timeout({ first: 15_000 }));
    return poll().pipe(expand((job) =>
      job.status === 'queued' || job.status === 'processing'
        ? timer(2000).pipe(switchMap(poll))
        : EMPTY,
    ));
  }

  showStoredPhoto(): void {
    if (!this.isAdult || !this.attempt || this.storedPhotoLoading) return;
    this.removeStoredPhoto();
    this.error = '';
    const version = this.storedPhotoVersion;
    this.storedPhotoLoading = true;
    this.service.photo(this.profileId, this.attempt.id).pipe(
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (photo) => {
        if (version !== this.storedPhotoVersion) return;
        this.storedPhotoLoading = false;
        this.storedPhotoUrl = URL.createObjectURL(photo);
      },
      error: () => {
        if (version !== this.storedPhotoVersion) return;
        this.storedPhotoLoading = false;
        this.error = 'Das Foto ist nicht mehr verfügbar oder konnte nicht geladen werden.';
      },
    });
  }

  removeStoredPhoto(): void {
    this.storedPhotoVersion++;
    if (this.storedPhotoUrl) URL.revokeObjectURL(this.storedPhotoUrl);
    this.storedPhotoUrl = null;
    this.storedPhotoLoading = false;
  }

  imageNotice(notice: string): string {
    switch (notice) {
      case 'moeglicherweise_gedruckt': return 'Die KI hält gedruckten Text für möglich. Das ist kein sicherer Nachweis.';
      case 'moeglicherweise_bildschirm': return 'Die KI hält ein Bildschirmfoto für möglich. Das ist kein sicherer Nachweis.';
      case 'nicht_beurteilbar': return 'Die KI konnte das Bild nicht sicher einschätzen.';
      default: return 'Die KI hat keine Auffälligkeit erkannt. Das ist keine sichere Prüfung.';
    }
  }

  private run(request: Observable<TrainingAttempt>, fallback: string, refresh = true, success = 'Übung abgeschlossen.'): void {
    this.busy = true;
    this.error = this.message = '';
    request.pipe(takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (attempt) => {
        this.busy = false;
        if (this.attempt?.id !== attempt.id || attempt.state !== 'draft') this.removePhoto();
        if (this.attempt?.id !== attempt.id) this.removeStoredPhoto();
        this.attempt = attempt;
        this.ratings = attempt.state === 'review' && attempt.feedback
          ? Object.fromEntries(attempt.feedback.items.map((item) => [item.position, item.status]))
          : {};
        this.selectedCategories = attempt.state === 'review' && attempt.feedback
          ? Object.fromEntries(attempt.feedback.items
            .filter((item) => item.status === 'fast' || item.status === 'falsch')
            .map((item) => [item.position, [...item.categories]]))
          : {};
        this.commandId = null;
        if (attempt.state === 'completed') {
          this.message = success;
          this.loadProgress();
        }
        if (refresh) this.loadHistory();
      },
      error: (error) => { this.busy = false; this.error = this.errorText(error, fallback); },
    });
  }

  private errorText(error: unknown, fallback: string): string {
    if (error instanceof HttpErrorResponse) return typeof error.error?.detail === 'string' ? error.error.detail : fallback;
    return error instanceof Error ? error.message : fallback;
  }
}
