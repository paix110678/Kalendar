import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { Subject, takeUntil } from 'rxjs';
import { AiAgent, ApiService } from '../../../services/api.service';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { VocabularyLesson, VocabularyService, VocabularySettings, VocabularyWord, WordInput } from '../../../services/vocabulary.service';
import { VocabularyTrainingComponent } from './training.component';
import { BookImportComponent } from './book-import.component';

@Component({
  selector: 'app-vocabulary',
  standalone: true,
  imports: [CommonModule, FormsModule, VocabularyTrainingComponent, BookImportComponent],
  templateUrl: './vocabulary.component.html',
  styleUrl: './vocabulary.component.css',
})
export class VocabularyComponent implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly calendar = inject(CalendarService);
  private readonly api = inject(ApiService);
  private readonly vocabulary = inject(VocabularyService);
  private readonly destroyRef = inject(DestroyRef);
  private readonly profileChanged = new Subject<void>();
  private readonly lessonChanged = new Subject<void>();

  children: User[] = [];
  selectedUserId: number | null = null;
  lessons: VocabularyLesson[] = [];
  selectedLesson: VocabularyLesson | null = null;
  words: VocabularyWord[] = [];
  settings: VocabularySettings | null = null;
  agents: AiAgent[] = [];
  selectedAgent: number | null = null;
  language = '';
  className = '';
  title = '';
  rows: { foreign: string; translation: string; example: string }[] = [this.emptyRow()];
  editingWordId: number | null = null;
  editRow = this.emptyRow();
  loadingLessons = false;
  loadingWords = false;
  loadingSettings = false;
  loadingAgents = false;
  lessonsLoaded = false;
  wordsLoaded = false;
  agentsLoaded = false;
  savingLesson = false;
  savingWords = false;
  savingSettings = false;
  savingWordEdit = false;
  suggestingWords = false;
  suggestionCount = 5;
  error = '';
  status = '';

  get isAdult(): boolean {
    return this.auth.currentAccount?.role === 'admin' || this.auth.currentAccount?.role === 'adult';
  }

  constructor() {
    inject(SessionBoundaryService).changes$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe(() => {
      this.resetProfile();
      this.children = [];
      this.selectedUserId = null;
    });
    this.destroyRef.onDestroy(() => {
      this.profileChanged.next();
      this.lessonChanged.next();
      this.profileChanged.complete();
      this.lessonChanged.complete();
    });
  }

  ngOnInit(): void {
    this.calendar.users$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((users) => {
      const account = this.auth.currentAccount;
      this.children = users.filter((user) =>
        (user.role === 'child_10' || user.role === 'child_14')
        && (this.isAdult || ((account?.role === 'child' || account?.role === 'teen') && account.profile_id === user.id)),
      );
      if (!this.children.some((child) => child.id === this.selectedUserId)) {
        this.selectChild(this.children[0]?.id ?? null);
      }
    });
  }

  selectChild(id: number | null): void {
    this.resetProfile();
    this.selectedUserId = this.children.some((child) => child.id === id) ? id : null;
    if (this.selectedUserId === null) return;
    this.loadLessons();
    if (this.isAdult) this.loadAgents();
  }

  private resetProfile(): void {
    this.profileChanged.next();
    this.resetLesson();
    this.lessons = [];
    this.agents = [];
    this.agentsLoaded = this.lessonsLoaded = false;
    this.loadingLessons = this.loadingAgents = this.savingLesson = false;
    this.language = this.className = this.title = this.error = this.status = '';
  }

  private resetLesson(): void {
    this.lessonChanged.next();
    this.selectedLesson = null;
    this.words = [];
    this.settings = null;
    this.selectedAgent = null;
    this.rows = [this.emptyRow()];
    this.editingWordId = null;
    this.editRow = this.emptyRow();
    this.wordsLoaded = this.loadingWords = this.loadingSettings = false;
    this.savingWords = this.savingSettings = this.savingWordEdit = false;
    this.suggestingWords = false;
    this.suggestionCount = 5;
  }

  loadLessons(): void {
    if (this.selectedUserId === null || this.loadingLessons) return;
    this.loadingLessons = true;
    this.lessonsLoaded = false;
    this.error = '';
    this.vocabulary.lessons(this.selectedUserId).pipe(
      takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (lessons) => {
        this.loadingLessons = false;
        this.lessonsLoaded = true;
        this.lessons = lessons;
        this.selectLesson(lessons[0]?.id ?? null);
      },
      error: (error) => { this.loadingLessons = false; this.error = this.message(error, 'Lektionen konnten nicht geladen werden.'); },
    });
  }

  loadAgents(): void {
    if (!this.isAdult || this.loadingAgents) return;
    this.loadingAgents = true;
    this.agentsLoaded = false;
    this.api.getAiAgents().pipe(takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (agents) => {
        this.agents = agents.filter((agent) => agent.fixed !== true);
        this.agentsLoaded = true;
        this.loadingAgents = false;
      },
      error: (error) => { this.loadingAgents = false; this.error = this.message(error, 'Lehrer konnten nicht geladen werden.'); },
    });
  }

  selectLesson(id: number | null): void {
    this.resetLesson();
    this.error = this.status = '';
    const lesson = this.lessons.find((item) => item.id === id);
    if (!lesson || this.selectedUserId === null) return;
    this.selectedLesson = lesson;
    const profile = this.selectedUserId;
    this.loadingWords = this.loadingSettings = true;
    this.vocabulary.words(profile, lesson.id).pipe(
      takeUntil(this.lessonChanged), takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (words) => { this.words = words; this.wordsLoaded = true; this.loadingWords = false; },
      error: (error) => { this.loadingWords = false; this.error = this.message(error, 'Wörter konnten nicht geladen werden.'); },
    });
    this.vocabulary.settings(profile, lesson.language).pipe(
      takeUntil(this.lessonChanged), takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (settings) => { this.settings = settings; this.selectedAgent = settings.agent_id; this.loadingSettings = false; },
      error: (error) => { this.loadingSettings = false; this.error = this.message(error, 'Lehrer-Einstellung konnte nicht geladen werden.'); },
    });
  }

  createLesson(): void {
    const language = this.language.trim();
    const className = this.className.trim();
    const title = this.title.trim();
    if (!this.isAdult || this.selectedUserId === null || this.savingLesson) return;
    if (language && (language === '.' || language === '..' || /[\/\\\x00-\x1f\x7f-\x9f]/.test(language))) {
      this.error = 'Der Sprachname darf weder /, \\ oder Steuerzeichen enthalten noch „.“ oder „..“ sein.';
      return;
    }
    if (!language || language.length > 50 || !className || className.length > 50 || !title || title.length > 100) {
      this.error = 'Bitte Fach/Sprache und Klasse (je maximal 50 Zeichen) sowie einen Titel (maximal 100 Zeichen) eingeben.';
      return;
    }
    this.error = this.status = '';
    this.savingLesson = true;
    this.vocabulary.createLesson(this.selectedUserId, language, title, className).pipe(
      takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (lesson) => {
        this.savingLesson = false;
        this.lessons = [...this.lessons, lesson];
        this.lessonsLoaded = true;
        this.language = this.className = this.title = '';
        this.selectLesson(lesson.id);
        this.status = 'Lektion angelegt.';
      },
      error: (error) => { this.savingLesson = false; this.error = this.message(error, 'Lektion konnte nicht angelegt werden.'); },
    });
  }

  addRow(): void {
    if (this.isAdult && !this.suggestingWords && this.rows.length < 40) this.rows.push(this.emptyRow());
  }

  removeRow(index: number): void {
    if (this.isAdult && !this.suggestingWords && this.rows.length > 1) this.rows.splice(index, 1);
  }

  agentsContainCurrent(): boolean {
    return this.agents.some((agent) => agent.id === this.settings?.agent_id);
  }

  editWord(word: VocabularyWord): void {
    if (!this.isAdult || this.savingWordEdit) return;
    this.editingWordId = word.id;
    this.editRow = { foreign: word.foreign, translation: word.translation, example: word.example ?? '' };
    this.error = this.status = '';
  }

  cancelEdit(): void {
    if (!this.savingWordEdit) this.editingWordId = null;
  }

  saveWordEdit(): void {
    if (!this.isAdult || this.selectedUserId === null || this.editingWordId === null || this.savingWordEdit) return;
    const item: WordInput = {
      foreign: this.editRow.foreign.trim(), translation: this.editRow.translation.trim(),
      example: this.editRow.example.trim() || null,
    };
    if (!item.foreign || !item.translation || item.foreign.length > 150 || item.translation.length > 150
      || (item.example?.length ?? 0) > 300) {
      this.error = 'Bitte beide Wörter (je höchstens 150 Zeichen) und optional ein Beispiel (höchstens 300 Zeichen) eingeben.';
      return;
    }
    this.error = this.status = '';
    this.savingWordEdit = true;
    this.vocabulary.updateWord(this.selectedUserId, this.editingWordId, item).pipe(
      takeUntil(this.lessonChanged), takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (word) => {
        this.words = this.words.map((existing) => existing.id === word.id ? word : existing);
        this.editingWordId = null;
        this.savingWordEdit = false;
        this.status = 'Wortpaar gespeichert.';
      },
      error: (error) => { this.savingWordEdit = false; this.error = this.message(error, 'Wortpaar konnte nicht gespeichert werden.'); },
    });
  }

  deleteWord(word: VocabularyWord): void {
    if (!this.isAdult || this.selectedUserId === null || this.savingWordEdit) return;
    if (!window.confirm('Wortpaar aus dieser Lektion entfernen? Es bleibt verschlüsselt im Verlauf gespeichert.')) return;
    this.error = this.status = '';
    this.savingWordEdit = true;
    this.vocabulary.deleteWord(this.selectedUserId, word.id).pipe(
      takeUntil(this.lessonChanged), takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: () => {
        this.words = this.words.filter((item) => item.id !== word.id);
        if (this.editingWordId === word.id) this.editingWordId = null;
        this.savingWordEdit = false;
        this.status = 'Wortpaar aus der Lektion entfernt.';
      },
      error: (error) => { this.savingWordEdit = false; this.error = this.message(error, 'Wortpaar konnte nicht entfernt werden.'); },
    });
  }

  addWords(): void {
    if (!this.isAdult || this.selectedUserId === null || !this.selectedLesson || this.savingWords || this.suggestingWords) return;
    const items: WordInput[] = this.rows.map((row) => ({
      foreign: row.foreign.trim(), translation: row.translation.trim(), example: row.example.trim() || null,
    }));
    if (items.length < 1 || items.length > 40 || items.some((item) =>
      !item.foreign || !item.translation || item.foreign.length > 150 || item.translation.length > 150
      || (item.example?.length ?? 0) > 300)) {
      this.error = 'Bitte für jedes Wortpaar beide Wörter (je höchstens 150 Zeichen) und optional ein Beispiel (höchstens 300 Zeichen) eingeben.';
      return;
    }
    this.error = this.status = '';
    this.savingWords = true;
    this.vocabulary.addWords(this.selectedUserId, this.selectedLesson.id, items).pipe(
      takeUntil(this.lessonChanged), takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (words) => {
        this.words = [...this.words, ...words];
        this.rows = [this.emptyRow()];
        this.savingWords = false;
        this.status = 'Wortpaare gespeichert.';
      },
      error: (error) => { this.savingWords = false; this.error = this.message(error, 'Wörter konnten nicht gespeichert werden.'); },
    });
  }

  suggestWords(): void {
    if (!this.isAdult || this.selectedUserId === null || !this.selectedLesson || this.savingWords
      || this.savingWordEdit || this.editingWordId !== null || this.suggestingWords) return;
    const drafts = this.rows
      .filter((row) => row.foreign.trim() || row.translation.trim() || row.example.trim())
      .map((row) => ({
        foreign: row.foreign.trim(),
        translation: row.translation.trim(),
        example: row.example.trim() || null,
      }));
    if (drafts.some((word) => !word.foreign || !word.translation)) {
      this.error = 'Vervollständige oder entferne unvollständige Wortpaare, bevor du Vorschläge erstellst.';
      return;
    }
    if (!Number.isInteger(this.suggestionCount) || this.suggestionCount < 1 || this.suggestionCount > 5
      || drafts.length + this.suggestionCount > 40) {
      this.error = 'Bitte wähle 1 bis 5 Vorschläge; zusammen mit deinen Eingaben sind höchstens 40 Wortpaare möglich.';
      return;
    }
    this.error = this.status = '';
    this.suggestingWords = true;
    const pending: { items: WordInput[] | null; done: boolean } = { items: null, done: false };
    this.vocabulary.suggestWords(this.selectedUserId, this.selectedLesson.id, this.suggestionCount, drafts).pipe(
      takeUntil(this.lessonChanged), takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (event) => {
        if (event.type === 'status') this.status = event.text;
        if (event.type === 'result') pending.items = event.items;
        if (event.type === 'done') pending.done = true;
      },
      error: (error) => {
        this.suggestingWords = false;
        this.status = '';
        this.error = this.message(error, 'Vokabelvorschläge konnten nicht erstellt werden.');
      },
      complete: () => {
        this.suggestingWords = false;
        if (!pending.done || pending.items === null) return;
        this.rows = [
          ...drafts.map((word) => ({ ...word, example: word.example ?? '' })),
          ...pending.items.map((word) => ({
            foreign: word.foreign, translation: word.translation, example: word.example ?? '',
          })),
        ];
        this.status = 'Bitte prüfe und bearbeite alle Vorschläge. Gespeichert wird erst nach deiner Bestätigung.';
      },
    });
  }

  saveTeacher(): void {
    if (!this.isAdult || this.selectedUserId === null || !this.selectedLesson || !this.settings
      || !this.agentsLoaded || this.savingSettings) return;
    this.error = this.status = '';
    this.savingSettings = true;
    this.vocabulary.saveSettings(this.selectedUserId, this.selectedLesson.language, this.selectedAgent).pipe(
      takeUntil(this.lessonChanged), takeUntil(this.profileChanged), takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (settings) => {
        this.settings = settings;
        this.selectedAgent = settings.agent_id;
        this.savingSettings = false;
        this.status = 'Lehrer-Auswahl gespeichert.';
      },
      error: (error) => { this.savingSettings = false; this.error = this.message(error, 'Lehrer-Auswahl konnte nicht gespeichert werden.'); },
    });
  }

  private emptyRow() { return { foreign: '', translation: '', example: '' }; }

  private message(error: unknown, fallback: string): string {
    return error instanceof HttpErrorResponse && typeof error.error?.detail === 'string' ? error.error.detail : fallback;
  }
}
