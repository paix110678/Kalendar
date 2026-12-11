import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HttpErrorResponse } from '@angular/common/http';
import { BehaviorSubject, Subject, of, throwError } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiService } from '../../../services/api.service';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { SessionBoundaryService } from '../../../services/session-boundary.service';
import { VocabularyService } from '../../../services/vocabulary.service';
import { VocabularyComponent } from './vocabulary.component';

describe('VocabularyComponent', () => {
  const child: User = {
    id: 10, name: 'Alex', role: 'child_10', current_points: 0,
    status_school: 'GREEN', status_sport: 'BASE', color_code: '#228be6',
    state_code: null, assigned_plan_id: null, is_active: true,
  };
  const lesson = { id: 1, title: 'Tiere', language: 'Englisch', class_name: '6b', created_at: '' };
  const word = { id: 2, foreign: 'cat', translation: 'Katze', example: null, box_level: 1, due_date: null };
  let fixture: ComponentFixture<VocabularyComponent>;
  let users: BehaviorSubject<User[]>;
  let changes: Subject<void>;
  let account: { role: string; profile_id: number | null };
  let api: {
    lessons: ReturnType<typeof vi.fn>; createLesson: ReturnType<typeof vi.fn>;
    words: ReturnType<typeof vi.fn>; addWords: ReturnType<typeof vi.fn>;
    suggestWords: ReturnType<typeof vi.fn>;
    settings: ReturnType<typeof vi.fn>; saveSettings: ReturnType<typeof vi.fn>;
    updateWord: ReturnType<typeof vi.fn>; deleteWord: ReturnType<typeof vi.fn>;
    tests: ReturnType<typeof vi.fn>; progress: ReturnType<typeof vi.fn>;
  };
  let agents: ReturnType<typeof vi.fn>;

  beforeEach(async () => {
    account = { role: 'adult', profile_id: null };
    users = new BehaviorSubject([child, { ...child, id: 11, name: 'Sam' }]);
    changes = new Subject<void>();
    api = {
      lessons: vi.fn(() => of([lesson])), createLesson: vi.fn(() => of(lesson)),
      words: vi.fn(() => of([word])), addWords: vi.fn(() => of([word])),
      suggestWords: vi.fn(() => of(
        { type: 'status', text: 'Erstelle Vorschläge' },
        { type: 'result', items: [{ foreign: 'wolf', translation: 'Wolf', example: null }] },
        { type: 'done' },
      )),
      settings: vi.fn(() => of({ language: 'Englisch', agent_id: null, agent_name: '' })),
      saveSettings: vi.fn(() => of({ language: 'Englisch', agent_id: 3, agent_name: 'Lehrer' })),
      updateWord: vi.fn(() => of({ ...word, translation: 'Kater' })),
      deleteWord: vi.fn(() => of(undefined)),
      tests: vi.fn(() => of([])),
      progress: vi.fn(() => of({ focus: null, items: [], level: 5, teacher_name: 'Standard-Lehrer' })),
    };
    agents = vi.fn(() => of([{ id: 3, name: 'Lehrer', system_prompt: '' }]));
    await TestBed.configureTestingModule({
      imports: [VocabularyComponent],
      providers: [
        { provide: AuthService, useValue: { currentAccount: account } },
        { provide: CalendarService, useValue: { users$: users } },
        { provide: SessionBoundaryService, useValue: { changes$: changes } },
        { provide: VocabularyService, useValue: api },
        { provide: ApiService, useValue: { getAiAgents: agents } },
      ],
    }).compileComponents();
    fixture = TestBed.createComponent(VocabularyComponent);
    fixture.detectChanges();
  });

  it('shows only the child’s own profile and no editing controls or agent request', () => {
    fixture.destroy();
    account.role = 'child';
    account.profile_id = 10;
    agents.mockClear();
    fixture = TestBed.createComponent(VocabularyComponent);
    fixture.detectChanges();
    expect(fixture.componentInstance.children.map((user) => user.id)).toEqual([10]);
    expect(fixture.nativeElement.textContent).toContain('Katze');
    expect(fixture.nativeElement.querySelector('input')).toBeNull();
    expect(fixture.nativeElement.textContent).not.toContain('Bearbeiten');
    expect(agents).not.toHaveBeenCalled();
    fixture.componentInstance.deleteWord(word);
    expect(api.deleteWord).not.toHaveBeenCalled();
  });

  it('rejects unsafe languages and exposes the error', () => {
    const component = fixture.componentInstance;
    component.title = 'Test';
    for (const language of ['.', '..', 'a/b', 'a\\b', 'a\u0001b']) {
      component.language = language;
      component.createLesson();
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelector('[role="alert"]').textContent).toContain('Sprachname');
    }
    expect(api.createLesson).not.toHaveBeenCalled();
  });

  it('requires a class before creating a collection and sends its subject, class and title', () => {
    const component = fixture.componentInstance;
    component.language = 'Englisch';
    component.title = 'Tiere';
    component.createLesson();
    expect(api.createLesson).not.toHaveBeenCalled();
    expect(component.error).toContain('Klasse');
    component.className = '6b';
    component.createLesson();
    expect(api.createLesson).toHaveBeenCalledWith(10, 'Englisch', 'Tiere', '6b');
  });

  it('sends trimmed word pairs, saves a teacher and edits and confirms deletion', () => {
    const component = fixture.componentInstance;
    component.rows = [{ foreign: ' dog ', translation: ' Hund ', example: ' ' }];
    component.addWords();
    expect(api.addWords).toHaveBeenCalledWith(10, 1, [{ foreign: 'dog', translation: 'Hund', example: null }]);
    component.selectedAgent = 3;
    component.saveTeacher();
    expect(api.saveSettings).toHaveBeenCalledWith(10, 'Englisch', 3);
    component.editWord(word);
    component.editRow.translation = 'Kater';
    component.saveWordEdit();
    expect(api.updateWord).toHaveBeenCalledWith(10, 2, { foreign: 'cat', translation: 'Kater', example: null });
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    component.deleteWord(word);
    expect(api.deleteWord).not.toHaveBeenCalled();
    component.deleteWord(word);
    expect(api.deleteWord).toHaveBeenCalledWith(10, 2);
    expect(component.words).toEqual([]);
    confirm.mockRestore();
  });

  it('filters the fixed certificate agent from the vocabulary teacher list', () => {
    agents.mockReturnValue(of([
      { id: -1, name: 'Zeugnis-Erkennungslehrer', system_prompt: '', fixed: true },
      { id: 3, name: 'Lehrer', system_prompt: '' },
    ]));

    fixture.componentInstance.loadAgents();

    expect(fixture.componentInstance.agents).toEqual([
      { id: 3, name: 'Lehrer', system_prompt: '' },
    ]);
  });

  it('uses confirmed learning context for editable text suggestions and never saves them automatically', () => {
    const component = fixture.componentInstance;
    component.suggestionCount = 1;
    component.rows = [{ foreign: 'dog', translation: 'Hund', example: '' }];
    component.suggestWords();
    expect(api.suggestWords).toHaveBeenCalledWith(10, 1, 1, [
      { foreign: 'dog', translation: 'Hund', example: null },
    ]);
    expect(component.rows).toEqual([
      { foreign: 'dog', translation: 'Hund', example: '' },
      { foreign: 'wolf', translation: 'Wolf', example: '' },
    ]);
    expect(component.status).toContain('Gespeichert wird erst nach deiner Bestätigung');
    expect(api.addWords).not.toHaveBeenCalled();

    component.addWords();
    expect(api.addWords).toHaveBeenCalledWith(10, 1, [
      { foreign: 'dog', translation: 'Hund', example: null },
      { foreign: 'wolf', translation: 'Wolf', example: null },
    ]);
  });

  it('updates the displayed learning level after saving another teacher', () => {
    api.progress.mockReturnValueOnce(of({ focus: null, items: [], level: 8, teacher_name: 'Lehrer' }));
    fixture.componentInstance.selectedAgent = 3;
    fixture.componentInstance.saveTeacher();
    fixture.detectChanges();
    expect(api.progress).toHaveBeenLastCalledWith(10, 'Englisch');
    expect(fixture.nativeElement.textContent).toContain('Lernniveau mit Lehrer: 8/10');
  });

  it('clears private data and ignores stale requests after a profile or session switch', () => {
    const pending = new Subject<typeof word[]>();
    api.words.mockReturnValueOnce(pending);
    const component = fixture.componentInstance;
    component.selectLesson(1);
    component.selectChild(11);
    pending.next([{ ...word, foreign: 'alt' }]);
    expect(component.selectedUserId).toBe(11);
    expect(component.words[0].foreign).toBe('cat');
    changes.next();
    expect(component.selectedUserId).toBeNull();
    expect(component.words).toEqual([]);
    expect(component.lessons).toEqual([]);
  });

  it('keeps entered data and displays server errors', () => {
    api.addWords.mockReturnValueOnce(throwError(() => new HttpErrorResponse({ status: 400, error: { detail: 'Serverfehler' } })));
    const component = fixture.componentInstance;
    component.rows = [{ foreign: 'dog', translation: 'Hund', example: '' }];
    component.addWords();
    expect(component.error).toBe('Serverfehler');
    expect(component.rows[0].foreign).toBe('dog');
  });

  it('excludes guests even if they have a child profile', () => {
    fixture.destroy();
    account.role = 'guest';
    account.profile_id = 10;
    api.lessons.mockClear();
    agents.mockClear();
    fixture = TestBed.createComponent(VocabularyComponent);
    fixture.detectChanges();
    expect(fixture.componentInstance.children).toEqual([]);
    expect(api.lessons).not.toHaveBeenCalled();
    expect(agents).not.toHaveBeenCalled();
  });

  it('validates word bounds and limits batches to 40', () => {
    const component = fixture.componentInstance;
    component.rows = [{ foreign: 'x'.repeat(151), translation: 'Hund', example: '' }];
    component.addWords();
    expect(api.addWords).not.toHaveBeenCalled();
    expect(component.error).toContain('150');
    component.rows = Array.from({ length: 40 }, () => ({ foreign: 'dog', translation: 'Hund', example: '' }));
    component.addRow();
    expect(component.rows).toHaveLength(40);
    component.rows.push({ foreign: 'cat', translation: 'Katze', example: '' });
    component.addWords();
    expect(api.addWords).not.toHaveBeenCalled();
  });
});
