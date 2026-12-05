import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of, Subject } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { SportEntry, SportEntryPayload, SportGoal, SportGoalPayload, SportPerson, SportService } from '../../../services/sport.service';
import { SportComponent } from './sport.component';

describe('SportComponent', () => {
  let fixture: ComponentFixture<SportComponent>;
  const parent: SportPerson = { id: 1, name: 'Elternteil', type: 'account' };
  const child: SportPerson = { id: 2, name: 'Kind', type: 'profile' };
  const people = vi.fn(() => of([parent, child]));
  const entries = vi.fn(() => of([] as SportEntry[]));
  const goals = vi.fn(() => of([] as SportGoal[]));
  const saveEntry = vi.fn((_person: SportPerson, entry: SportEntryPayload) => of({ id: 10, ...entry }));
  const saveGoal = vi.fn((_person: SportPerson, goal: SportGoalPayload) => of({ id: 20, ...goal }));
  const recognize = vi.fn(() => of({ text: 'Steps: 4500' }));

  beforeEach(async () => {
    vi.clearAllMocks();
    await TestBed.configureTestingModule({
      imports: [SportComponent],
      providers: [{ provide: SportService, useValue: { people, entries, goals, saveEntry, saveGoal, recognize } }],
    }).compileComponents();
    fixture = TestBed.createComponent(SportComponent);
    fixture.detectChanges();
  });

  it('saves values and goals for the selected child and shows the latest value by date', () => {
    const component = fixture.componentInstance;
    component.selectPerson(child);
    component.newEntry();
    if (!component.draft) throw new Error('Expected entry editor');
    component.draft.date = '2026-11-30';
    component.draft.source = 'Garmin';
    component.draft.metrics = [{ name: 'Schritte', value: 4200, unit: '' }];
    component.saveEntry();
    component.newGoal();
    if (!component.goalDraft) throw new Error('Expected goal editor');
    component.goalDraft.title = 'Spazieren gehen';
    component.saveGoal();
    expect(saveEntry).toHaveBeenCalledWith(child, expect.objectContaining({ source: 'Garmin' }), null);
    expect(saveGoal).toHaveBeenCalledWith(child, expect.objectContaining({ title: 'Spazieren gehen' }), null);
    component.entries.push({ id: 11, date: '2026-11-01', source: '', recognized_text: '',
      metrics: [{ name: 'Schritte', value: 1000, unit: '' }] });
    expect(component.latestMetrics).toEqual([{ name: 'Schritte', value: 4200, unit: '', date: '2026-11-30' }]);
    expect(component.timeline.map((entry) => entry.id)).toEqual([10, 11]);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Spazieren gehen');
  });

  it('does not show a late save under another account', () => {
    const component = fixture.componentInstance;
    const pending = new Subject<SportEntry>();
    saveEntry.mockReturnValueOnce(pending);
    component.newEntry();
    if (!component.draft) throw new Error('Expected entry editor');
    component.draft.metrics = [{ name: 'Schritte', value: 500, unit: '' }];
    const payload = { ...component.draft, metrics: [{ name: 'Schritte', value: 500, unit: '' }] };
    component.saveEntry();
    component.selectPerson(child);
    pending.next({ id: 10, ...payload });
    pending.complete();
    expect(component.entries).toEqual([]);
  });

  it('offers only clear recognized values for review', () => {
    const component = fixture.componentInstance;
    component.newEntry();
    if (!component.draft) throw new Error('Expected entry editor');
    component.draft.recognized_text = 'Steps: 4500\nGewicht\n72,5 kg\nDistanz: 1.234 km';
    expect(component.suggestions).toEqual([
      { name: 'Schritte', value: 4500, unit: '' },
      { name: 'Gewicht', value: 72.5, unit: 'kg' },
    ]);
    component.addSuggestions();
    expect(component.draft.metrics).toEqual([
      { name: 'Schritte', value: 4500, unit: '' },
      { name: 'Gewicht', value: 72.5, unit: 'kg' },
    ]);
    expect(component.suggestions).toEqual([]);
  });

  it('reads a screenshot for the selected child without saving it automatically', () => {
    const component = fixture.componentInstance;
    component.selectPerson(child);
    component.newEntry();
    const input = document.createElement('input');
    input.type = 'file';
    const file = new File(['image'], 'screen.png', { type: 'image/png' });
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });
    component.readPhoto(event);
    expect(recognize).toHaveBeenCalledWith(child, file);
    expect(component.draft?.recognized_text).toBe('Steps: 4500');
    expect(component.suggestions[0]).toEqual({ name: 'Schritte', value: 4500, unit: '' });
    expect(saveEntry).not.toHaveBeenCalled();
  });

  it('offers camera capture and existing image files', () => {
    fixture.componentInstance.newEntry();
    fixture.detectChanges();
    const inputs = fixture.nativeElement.querySelectorAll('input[type="file"]') as NodeListOf<HTMLInputElement>;
    expect(inputs).toHaveLength(2);
    expect(inputs[0].getAttribute('capture')).toBe('environment');
    expect(inputs[1].hasAttribute('capture')).toBe(false);
    const readPhoto = vi.spyOn(fixture.componentInstance, 'readPhoto');
    inputs[1].dispatchEvent(new Event('change'));
    expect(readPhoto).toHaveBeenCalledOnce();
  });
});
