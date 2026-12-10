import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, EventEmitter, Input, OnChanges, Output, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { EMPTY, Observable, Subject, expand, switchMap, takeUntil, timer } from 'rxjs';
import { compressHomeworkPhoto } from '../../../services/homework-image';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { ImportEvent, PhotoImportJob, VocabularyService, VocabularyWord, WordInput } from '../../../services/vocabulary.service';

@Component({
  selector: 'app-book-import',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './book-import.component.html',
  styleUrl: './book-import.component.css',
})
export class BookImportComponent implements OnChanges {
  @Input({ required: true }) profileId!: number;
  @Input({ required: true }) lessonId!: number;
  @Input({ required: true }) language!: string;
  @Output() readonly imported = new EventEmitter<VocabularyWord[]>();

  private readonly vocabulary = inject(VocabularyService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly contextChanged = new Subject<void>();
  private photoVersion = 0;
  image: File | null = null;
  documentFile: File | null = null;
  documentName = '';
  sourceText = '';
  imageUrl: string | null = null;
  reading = false;
  scanning = false;
  saving = false;
  rows: { foreign: string; translation: string; example: string }[] | null = null;
  error = '';
  status = '';

  get busy(): boolean { return this.reading || this.scanning || this.saving; }

  constructor() {
    inject(SessionBoundaryService).changes$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => this.reset());
    this.destroyRef.onDestroy(() => {
      this.reset();
      this.contextChanged.complete();
    });
  }

  ngOnChanges(): void { this.reset(); }

  private reset(): void {
    this.contextChanged.next();
    this.clearPhoto();
    this.rows = null;
    this.documentFile = null;
    this.documentName = '';
    this.sourceText = '';
    this.scanning = this.saving = false;
    this.error = this.status = '';
  }

  private clearPhoto(): void {
    this.photoVersion++;
    if (this.imageUrl) URL.revokeObjectURL(this.imageUrl);
    this.imageUrl = null;
    this.image = null;
    this.reading = false;
  }

  async readPhoto(event: Event): Promise<void> {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length || this.busy) return;
    const source = input.files[0];
    input.value = '';
    this.clearPhoto();
    this.rows = null;
    this.error = this.status = '';
    const version = this.photoVersion;
    this.reading = true;
    try {
      const image = await compressHomeworkPhoto(source, 896);
      if (version !== this.photoVersion) return;
      if (image.size > 2 * 1024 * 1024) throw new Error('Das verkleinerte Foto ist größer als 2 MB. Bitte wähle ein anderes Bild.');
      const imageUrl = URL.createObjectURL(image);
      this.image = image;
      this.imageUrl = imageUrl;
      this.status = 'Foto ausgewählt. Die automatische Erkennung startet gleich.';
    } catch (error) {
      if (version === this.photoVersion) this.error = this.errorText(error, 'Das Foto konnte nicht vorbereitet werden.');
    } finally {
      if (version === this.photoVersion) this.reading = false;
    }
    if (version !== this.photoVersion || !this.image) return;
    await new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
    if (version === this.photoVersion && this.image) this.scan();
  }

  scan(): void {
    if (!this.image || this.busy) return;
    const image = this.image;
    this.scanning = true;
    this.rows = null;
    this.error = '';
    this.status = 'Das Foto wird hochgeladen und zur Erkennung eingereiht.';
    this.vocabulary.startPhotoImport(this.profileId, this.lessonId, image).pipe(
      switchMap(({ job_id }) => {
        this.status = 'Das Foto wartet auf die lokale KI.';
        return this.vocabulary.photoImportJob(this.profileId, this.lessonId, job_id).pipe(
          expand((job) => job.status === 'queued' || job.status === 'processing'
            ? timer(2000).pipe(switchMap(() => this.vocabulary.photoImportJob(this.profileId, this.lessonId, job_id)))
            : EMPTY),
        );
      }),
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (job) => this.handlePhotoImportJob(job),
      error: (error) => {
        this.scanning = false;
        this.status = '';
        this.error = this.errorText(error, 'Das Foto konnte nicht ausgewertet werden.');
      },
    });
  }

  private handlePhotoImportJob(job: PhotoImportJob): void {
    if (job.status === 'queued') {
      this.status = 'Das Foto wartet auf die lokale KI.';
      return;
    }
    if (job.status === 'processing') {
      this.status = 'Die lokale KI wertet das Foto aus.';
      return;
    }
    this.scanning = false;
    if (job.status === 'error') {
      this.status = '';
      this.error = job.error || 'Das Foto konnte nicht ausgewertet werden. Bitte versuche es erneut.';
      return;
    }
    if (!Array.isArray(job.items)) {
      this.status = '';
      this.error = 'Die Fotoauswertung hat keine gültige Wortliste geliefert.';
      return;
    }
    this.rows = job.items.map((item) => ({
      foreign: item.foreign, translation: item.translation, example: item.example ?? '',
    }));
    this.status = this.rows.length
      ? 'Bitte kontrolliere alle Vorschläge. Gespeichert wird erst nach deiner Bestätigung.'
      : 'Keine Wortpaare sicher erkannt. Bitte versuche ein anderes Foto.';
  }

  readDocument(event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length || this.busy) return;
    const file = input.files[0];
    input.value = '';
    this.documentFile = null;
    this.documentName = '';
    this.error = this.status = '';
    const extension = file.name.split('.').pop()?.toLowerCase();
    if (!['txt', 'pdf', 'docx'].includes(extension ?? '')) {
      this.error = 'Bitte eine TXT-, PDF- oder DOCX-Datei auswählen.';
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      this.error = 'Die Datei darf höchstens 5 MB groß sein.';
      return;
    }
    this.documentFile = file;
    this.documentName = file.name;
    this.error = this.status = '';
  }

  scanDocument(): void {
    if (!this.documentFile || this.busy) return;
    this.startPreview(this.vocabulary.previewDocumentImport(this.profileId, this.lessonId, this.documentFile));
  }

  scanText(): void {
    const text = this.sourceText.trim();
    if (this.busy) return;
    if (!text) {
      this.error = 'Bitte füge zuerst eine Vokabelliste ein.';
      return;
    }
    if (text.length > 30_000) {
      this.error = 'Der Text darf höchstens 30.000 Zeichen enthalten.';
      return;
    }
    const file = new File([text], 'eingefuegte-vokabeln.txt', { type: 'text/plain' });
    this.startPreview(this.vocabulary.previewDocumentImport(this.profileId, this.lessonId, file));
  }

  private startPreview(preview: Observable<ImportEvent>): void {
    this.scanning = true;
    this.rows = null;
    this.error = '';
    this.status = 'Die Vokabeln werden an die lokale KI gesendet.';
    const pending: { items: WordInput[] | null; done: boolean } = { items: null, done: false };
    preview.pipe(
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (event) => {
        if (event.type === 'status') this.status = event.text;
        if (event.type === 'result') pending.items = event.items;
        if (event.type === 'done') pending.done = true;
      },
      error: (error) => { this.scanning = false; this.status = ''; this.error = this.errorText(error, 'Die Vokabeln konnten nicht gelesen werden.'); },
      complete: () => {
        this.scanning = false;
        if (!pending.done || pending.items === null) return;
        this.rows = pending.items.map((item) => ({
          foreign: item.foreign, translation: item.translation, example: item.example ?? '',
        }));
        this.documentFile = null;
        this.documentName = '';
        this.status = this.rows.length
          ? 'Bitte kontrolliere alle Vorschläge. Gespeichert wird erst nach deiner Bestätigung.'
          : 'Keine Wortpaare sicher erkannt. Bitte versuche ein anderes Foto.';
      },
    });
  }

  remove(index: number): void {
    if (!this.busy) this.rows?.splice(index, 1);
  }

  cancelScan(): void {
    if (!this.scanning) return;
    this.contextChanged.next();
    this.scanning = false;
    this.clearPhoto();
    this.documentFile = null;
    this.documentName = '';
    this.rows = null;
    this.error = '';
    this.status = 'Abgebrochen. Eine bereits gestartete KI-Verarbeitung läuft im Hintergrund zu Ende.';
  }

  save(): void {
    if (!this.rows?.length || this.busy) return;
    const items: WordInput[] = this.rows.map((row) => ({
      foreign: row.foreign.trim(), translation: row.translation.trim(), example: row.example.trim() || null,
    }));
    if (items.length > 40 || items.some((item) => !item.foreign || !item.translation
      || item.foreign.length > 150 || item.translation.length > 150 || (item.example?.length ?? 0) > 300)) {
      this.error = 'Bitte alle Wortpaare prüfen: Beide Wörter sind erforderlich und dürfen je höchstens 150 Zeichen lang sein.';
      return;
    }
    this.saving = true;
    this.error = this.status = '';
    this.vocabulary.addWords(this.profileId, this.lessonId, items).pipe(
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (words) => {
        this.saving = false;
        this.rows = null;
        this.clearPhoto();
        this.status = `${words.length} Wortpaare gespeichert.`;
        this.imported.emit(words);
      },
      error: (error) => { this.saving = false; this.error = this.errorText(error, 'Wortpaare konnten nicht gespeichert werden.'); },
    });
  }

  private errorText(error: unknown, fallback: string): string {
    if (error instanceof HttpErrorResponse) {
      let body: unknown = error.error;
      if (typeof body === 'string') {
        try { body = JSON.parse(body); } catch { return fallback; }
      }
      if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') return body.detail;
    }
    return error instanceof Error && !(error instanceof HttpErrorResponse) ? error.message : fallback;
  }
}
