import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, EventEmitter, Input, OnChanges, Output, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { Subject, takeUntil } from 'rxjs';
import { compressHomeworkPhoto } from '../../../services/homework-image';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { VocabularyService, VocabularyWord, WordInput } from '../../../services/vocabulary.service';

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
      this.image = image;
      this.imageUrl = URL.createObjectURL(image);
      this.status = 'Foto bereit. Prüfe, ob die Vokabeln gut lesbar sind.';
    } catch (error) {
      if (version === this.photoVersion) this.error = this.errorText(error, 'Das Foto konnte nicht vorbereitet werden.');
    } finally {
      if (version === this.photoVersion) this.reading = false;
    }
  }

  scan(): void {
    if (!this.image || this.busy) return;
    this.scanning = true;
    this.rows = null;
    this.error = '';
    this.status = 'Das Foto wird an die lokale KI gesendet.';
    const pending: { items: WordInput[] | null; done: boolean } = { items: null, done: false };
    this.vocabulary.previewImport(this.profileId, this.lessonId, this.image).pipe(
      takeUntil(this.contextChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (event) => {
        if (event.type === 'status') this.status = event.text;
        if (event.type === 'result') pending.items = event.items;
        if (event.type === 'done') pending.done = true;
      },
      error: (error) => { this.scanning = false; this.status = ''; this.error = this.errorText(error, 'Die Vokabelseite konnte nicht gelesen werden.'); },
      complete: () => {
        this.scanning = false;
        if (!pending.done || pending.items === null) return;
        this.rows = pending.items.map((item) => ({
          foreign: item.foreign, translation: item.translation, example: item.example ?? '',
        }));
        this.clearPhoto();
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
