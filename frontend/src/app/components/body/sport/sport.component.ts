import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { finalize, forkJoin } from 'rxjs';
import { SportEntry, SportEntryPayload, SportGoal, SportGoalPayload, SportMetric, SportPerson, SportService } from '../../../services/sport.service';

interface DraftMetric { name: string; value: number | null; unit: string; }
interface EntryDraft { date: string; source: string; recognized_text: string; metrics: DraftMetric[]; }

function today(): string {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

@Component({
  selector: 'app-sport',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './sport.component.html',
  styleUrl: './sport.component.css',
})
export class SportComponent implements OnInit {
  private readonly service = inject(SportService);
  private readonly destroyRef = inject(DestroyRef);
  people: SportPerson[] = [];
  selectedPerson: SportPerson | null = null;
  entries: SportEntry[] = [];
  goals: SportGoal[] = [];
  loading = true;
  busy = false;
  error = '';
  draft: EntryDraft | null = null;
  entryId: number | null = null;
  goalDraft: SportGoalPayload | null = null;
  goalId: number | null = null;
  private version = 0;

  ngOnInit(): void {
    this.service.people().pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (people) => {
        this.people = people;
        this.selectPerson(people[0] ?? null);
      },
      error: (error: unknown) => {
        this.loading = false;
        this.error = this.errorMessage(error, 'Sportdaten konnten nicht geladen werden.');
      },
    });
  }

  selectPerson(person: SportPerson | null): void {
    this.selectedPerson = person;
    this.entries = [];
    this.goals = [];
    this.draft = null;
    this.goalDraft = null;
    this.error = '';
    const version = ++this.version;
    if (person === null) {
      this.loading = false;
      return;
    }
    this.loading = true;
    forkJoin({ entries: this.service.entries(person), goals: this.service.goals(person) })
      .pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: ({ entries, goals }) => {
          if (version !== this.version) return;
          this.entries = entries;
          this.goals = goals;
          this.loading = false;
        },
        error: (error: unknown) => {
          if (version !== this.version) return;
          this.error = this.errorMessage(error, 'Sportdaten konnten nicht geladen werden.');
          this.loading = false;
        },
      });
  }

  get timeline(): SportEntry[] {
    return [...this.entries].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
  }

  get latestMetrics(): (SportMetric & { date: string })[] {
    const seen = new Set<string>();
    return this.timeline.flatMap((entry) => entry.metrics
      .filter((metric) => {
        const key = `${metric.name.trim().toLocaleLowerCase('de-DE')}\0${metric.unit.trim().toLocaleLowerCase('de-DE')}`;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      })
      .map((metric) => ({ ...metric, date: entry.date })));
  }

  newEntry(): void {
    this.entryId = null;
    this.draft = { date: today(), source: '', recognized_text: '', metrics: [{ name: '', value: null, unit: '' }] };
    this.goalDraft = null;
    this.error = '';
  }

  editEntry(entry: SportEntry): void {
    this.entryId = entry.id;
    this.draft = { date: entry.date, source: entry.source, recognized_text: entry.recognized_text,
      metrics: entry.metrics.map((metric) => ({ ...metric })) };
    this.goalDraft = null;
    this.error = '';
  }

  addMetric(): void { this.draft?.metrics.push({ name: '', value: null, unit: '' }); }
  removeMetric(index: number): void { this.draft?.metrics.splice(index, 1); }

  get suggestions(): SportMetric[] {
    if (!this.draft) return [];
    const labels: Record<string, string> = {
      schritte: 'Schritte', steps: 'Schritte', gewicht: 'Gewicht', weight: 'Gewicht',
      distanz: 'Distanz', distance: 'Distanz', herzfrequenz: 'Herzfrequenz',
      'heart rate': 'Herzfrequenz', kalorien: 'Kalorien', calories: 'Kalorien',
    };
    const labelPattern = '(Schritte|Steps|Gewicht|Weight|Distanz|Distance|Herzfrequenz|Heart rate|Kalorien|Calories)';
    const valuePattern = '(\\d{1,9}(?:[.,]\\d{1,2})?)\\s*(kg|km|mi|bpm|kcal)?';
    const combined = new RegExp(`^${labelPattern}\\s*:?\\s*${valuePattern}$`, 'i');
    const labelOnly = new RegExp(`^${labelPattern}\\s*:?$`, 'i');
    const valueOnly = new RegExp(`^${valuePattern}$`, 'i');
    const lines = this.draft.recognized_text.split(/\r?\n/).map((line) => line.trim());
    const known = new Set(this.draft.metrics.map((metric) => metric.name.trim().toLocaleLowerCase('de-DE')));
    const suggestions: SportMetric[] = [];
    for (let index = 0; index < lines.length; index++) {
      const match = lines[index].match(combined);
      const label = match ? null : lines[index].match(labelOnly);
      const value = label ? lines[index + 1]?.match(valueOnly) : null;
      const labelText = match?.[1] ?? label?.[1];
      const valueText = match?.[2] ?? value?.[1];
      if (!labelText || !valueText) continue;
      if (!match) index++;
      const name = labels[labelText.toLocaleLowerCase('de-DE')];
      const key = name.toLocaleLowerCase('de-DE');
      if (known.has(key)) continue;
      known.add(key);
      suggestions.push({ name, value: Number(valueText.replace(',', '.')), unit: match?.[3] ?? value?.[2] ?? '' });
    }
    return suggestions;
  }

  addSuggestions(): void {
    if (!this.draft) return;
    const suggestions = this.suggestions;
    if (suggestions.length && this.draft.metrics.length === 1
      && !this.draft.metrics[0].name && this.draft.metrics[0].value === null && !this.draft.metrics[0].unit) {
      this.draft.metrics = [];
    }
    this.draft.metrics.push(...suggestions.slice(0, 50 - this.draft.metrics.length));
  }

  readPhoto(event: Event): void {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) || !input.files?.length || this.selectedPerson === null || this.busy) return;
    const file = input.files[0];
    input.value = '';
    if (file.size > 8 * 1024 * 1024) {
      this.error = 'Das Foto darf höchstens 8 MB groß sein.';
      return;
    }
    this.error = '';
    this.busy = true;
    const version = this.version;
    this.service.recognize(this.selectedPerson, file).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: ({ text }) => { if (version === this.version && this.draft) this.draft.recognized_text = text; },
      error: (error: unknown) => {
        if (version === this.version) this.error = this.errorMessage(error, 'Das Foto konnte nicht eingelesen werden.');
      },
    });
  }

  saveEntry(): void {
    if (!this.draft || this.selectedPerson === null || this.busy) return;
    const metrics: SportMetric[] = [];
    for (const metric of this.draft.metrics) {
      if (!metric.name.trim() || metric.value === null || !Number.isFinite(metric.value)) {
        this.error = 'Bitte für jeden Wert eine Bezeichnung und eine gültige Zahl eingeben.';
        return;
      }
      metrics.push({ name: metric.name.trim(), value: metric.value, unit: metric.unit.trim() });
    }
    if (!this.draft.date || metrics.length === 0) {
      this.error = 'Bitte ein Datum und mindestens einen Wert eingeben.';
      return;
    }
    const payload: SportEntryPayload = { ...this.draft, source: this.draft.source.trim(), metrics };
    const version = this.version;
    this.busy = true;
    this.error = '';
    this.service.saveEntry(this.selectedPerson, payload, this.entryId).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: (entry) => {
        if (version !== this.version) return;
        this.entries = [entry, ...this.entries.filter((item) => item.id !== entry.id)];
        this.draft = null;
      },
      error: (error: unknown) => {
        if (version === this.version) this.error = this.errorMessage(error, 'Der Eintrag konnte nicht gespeichert werden.');
      },
    });
  }

  deleteEntry(entry: SportEntry): void {
    if (this.selectedPerson === null || this.busy || !window.confirm('Diesen Verlaufseintrag löschen?')) return;
    const version = this.version;
    this.busy = true;
    this.error = '';
    this.service.deleteEntry(this.selectedPerson, entry.id).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: () => { if (version === this.version) this.entries = this.entries.filter((item) => item.id !== entry.id); },
      error: (error: unknown) => {
        if (version === this.version) this.error = this.errorMessage(error, 'Der Eintrag konnte nicht gelöscht werden.');
      },
    });
  }

  newGoal(): void {
    this.goalId = null;
    this.goalDraft = { title: '', description: '', achieved: false };
    this.draft = null;
    this.error = '';
  }

  editGoal(goal: SportGoal): void {
    this.goalId = goal.id;
    this.goalDraft = { title: goal.title, description: goal.description, achieved: goal.achieved };
    this.draft = null;
    this.error = '';
  }

  saveGoal(): void {
    if (!this.goalDraft || this.selectedPerson === null || this.busy) return;
    if (!this.goalDraft.title.trim()) {
      this.error = 'Bitte gib deinem Ziel eine Bezeichnung.';
      return;
    }
    const payload = { ...this.goalDraft, title: this.goalDraft.title.trim() };
    const version = this.version;
    this.busy = true;
    this.error = '';
    this.service.saveGoal(this.selectedPerson, payload, this.goalId).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: (goal) => {
        if (version !== this.version) return;
        this.goals = [goal, ...this.goals.filter((item) => item.id !== goal.id)];
        this.goalDraft = null;
      },
      error: (error: unknown) => {
        if (version === this.version) this.error = this.errorMessage(error, 'Das Ziel konnte nicht gespeichert werden.');
      },
    });
  }

  deleteGoal(goal: SportGoal): void {
    if (this.selectedPerson === null || this.busy || !window.confirm('Dieses Ziel löschen?')) return;
    const version = this.version;
    this.busy = true;
    this.error = '';
    this.service.deleteGoal(this.selectedPerson, goal.id).pipe(
      takeUntilDestroyed(this.destroyRef), finalize(() => this.busy = false),
    ).subscribe({
      next: () => { if (version === this.version) this.goals = this.goals.filter((item) => item.id !== goal.id); },
      error: (error: unknown) => {
        if (version === this.version) this.error = this.errorMessage(error, 'Das Ziel konnte nicht gelöscht werden.');
      },
    });
  }

  private errorMessage(error: unknown, fallback: string): string {
    console.error(fallback, error);
    return error instanceof HttpErrorResponse && typeof error.error?.detail === 'string' ? error.error.detail : fallback;
  }
}
