import { ComponentFixture, TestBed } from '@angular/core/testing';
import { HttpErrorResponse } from '@angular/common/http';
import { Subject, of, throwError } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AiAgent, ApiService } from '../../../../../services/api.service';
import { AdminEditorActions } from '../../action-footer/action-footer.component';
import { AiAgentsComponent } from './ai-agents.component';

describe('AiAgentsComponent', () => {
  let fixture: ComponentFixture<AiAgentsComponent>;
  const agent: AiAgent = { id: 3, name: 'Helfer', system_prompt: 'Erste Zeile\nZweite Zeile' };
  const api = {
    createAiAgent: vi.fn(),
    updateAiAgent: vi.fn(),
    deleteAiAgent: vi.fn(),
  };

  beforeEach(async () => {
    vi.clearAllMocks();
    await TestBed.configureTestingModule({
      imports: [AiAgentsComponent], providers: [{ provide: ApiService, useValue: api }],
    }).compileComponents();
    fixture = TestBed.createComponent(AiAgentsComponent);
    fixture.componentRef.setInput('agents', [agent]);
    fixture.componentRef.setInput('selectedId', null);
    fixture.detectChanges();
  });

  it('validates trimmed fields and creates an agent with multiline description', async () => {
    const component = fixture.componentInstance;
    component.name = '  ';
    component.description = '  ';
    component.save();
    expect(api.createAiAgent).not.toHaveBeenCalled();
    expect(component.error).toContain('dürfen nicht leer');
    component.name = 'x'.repeat(101);
    component.description = 'Prompt';
    component.save();
    expect(api.createAiAgent).not.toHaveBeenCalled();
    component.name = 'Helfer';
    component.description = 'x'.repeat(10001);
    component.save();
    expect(api.createAiAgent).not.toHaveBeenCalled();
    component.name = '  Helfer ';
    component.description = ' Erste Zeile\nZweite Zeile  ';
    api.createAiAgent.mockReturnValue(of(agent));
    const ids: Array<number | null> = [];
    component.selectedIdChange.subscribe((id) => ids.push(id));
    component.save();
    expect(api.createAiAgent).toHaveBeenCalledWith({ name: 'Helfer', system_prompt: agent.system_prompt });
    expect(ids).toEqual([3]);
    expect(component.agents).toEqual([agent]);
    fixture.detectChanges();
    // NgModel writes programmatic model changes to the control asynchronously.
    await fixture.whenStable();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Der Zeugnis-Agent ist fest vorgegeben');
    expect(fixture.nativeElement.querySelector('textarea').value).toBe(agent.system_prompt);
    const hint = fixture.nativeElement.querySelector('#agent-description-hint') as HTMLElement;
    expect(hint.textContent).toContain('unverschlüsselt im Familienbackup');
    expect(hint.textContent).toContain('keine persönlichen oder sensiblen Daten');
    expect(fixture.nativeElement.querySelector('textarea').getAttribute('aria-describedby')).toBe(hint.id);
  });

  it('offers the four agent areas and prefills an editable matching description', () => {
    const component = fixture.componentInstance;
    const select = fixture.nativeElement.querySelector('select') as HTMLSelectElement;
    expect(Array.from(select.options).map((option) => option.value))
      .toEqual(['', 'Ernährung', 'Schule', 'Sport', 'Finanzen']);

    const examples = [
      ['Ernährung', 'altersgerechte Ideen für Mahlzeiten'],
      ['Schule', 'geduldige Lernbegleitung'],
      ['Sport', 'sicherheitsbewusster Bewegungs- und Sportcoach'],
      ['Finanzen', 'altersgerechte Finanzlern-Hilfe'],
    ] as const;
    for (const [area, phrase] of examples) {
      component.applyArea(area);
      expect(component.description).toContain(phrase);
    }

    component.description = 'Eigene Beschreibung';
    component.applyArea('');
    expect(component.description).toBe('Eigene Beschreibung');
    fixture.componentRef.setInput('selectedId', 3);
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('select')).toBeNull();
  });

  it('shows the fixed certificate agent with an editable prompt and no delete action', () => {
    const fixed: AiAgent = {
      id: -1,
      name: 'Zeugnis-Erkennungslehrer',
      system_prompt: 'Fester deutscher Zeugnis-Prompt',
      fixed: true,
    };
    fixture.componentRef.setInput('agents', [fixed]);
    fixture.componentRef.setInput('selectedId', -1);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    let actions!: AdminEditorActions;
    component.editorActionsChange.subscribe((value) => actions = value);
    component.publishActions();

    expect(component.fixedAgent).toBe(true);
    expect(component.name).toBe('Zeugnis-Erkennungslehrer');
    expect(component.description).toBe('Fester deutscher Zeugnis-Prompt');
    expect(actions.dirty).toBe(false);
    expect(actions.canDelete).toBe(false);
    expect(actions.hideSave).toBe(false);
    expect(actions.hideCancel).toBe(false);
    expect(fixture.nativeElement.textContent).toContain('Systemprompt kann bearbeitet werden');
    expect(fixture.nativeElement.querySelector('input').readOnly).toBe(true);
    expect(fixture.nativeElement.querySelector('textarea').readOnly).toBe(false);

    component.description = 'Geänderter deutscher Zeugnis-Prompt';
    api.updateAiAgent.mockReturnValue(of({
      ...fixed,
      system_prompt: 'Geänderter deutscher Zeugnis-Prompt',
    }));
    component.save();
    expect(api.updateAiAgent).toHaveBeenCalledWith(-1, {
      name: 'Zeugnis-Erkennungslehrer',
      system_prompt: 'Geänderter deutscher Zeugnis-Prompt',
    });
    component.delete();
    expect(api.createAiAgent).not.toHaveBeenCalled();
    expect(api.deleteAiAgent).not.toHaveBeenCalled();
  });

  it('edits, cancels and preserves the draft on error while busy disables actions', () => {
    fixture.componentRef.setInput('selectedId', 3);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    let actions!: AdminEditorActions;
    component.editorActionsChange.subscribe((value) => actions = value);
    component.name = 'Neu';
    component.publishActions();
    expect(actions.dirty).toBe(true);
    actions.cancel();
    expect(component.name).toBe('Helfer');
    component.name = 'Neu';
    const response = new Subject<AiAgent>();
    api.updateAiAgent.mockReturnValue(response);
    component.save();
    expect(actions.busy).toBe(true);
    expect(api.updateAiAgent).toHaveBeenCalledWith(3, { name: 'Neu', system_prompt: agent.system_prompt });
    response.error(new Error('offline'));
    expect(component.name).toBe('Neu');
    expect(component.error).toContain('nicht gespeichert');
    expect(actions.busy).toBe(false);
    api.updateAiAgent.mockReturnValue(of({ ...agent, name: 'Neu' }));
    component.save();
    expect(component.agents[0].name).toBe('Neu');
    expect(actions.dirty).toBe(false);
  });

  it('retains the agent when deletion is cancelled or fails', () => {
    fixture.componentRef.setInput('selectedId', 3);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    api.deleteAiAgent.mockReturnValue(throwError(() => new HttpErrorResponse({
      status: 499, error: { code: 'SAVE_CANCELLED' },
    })));
    component.delete();
    expect(component.agents).toEqual([agent]);
    expect(component.error).toBe('');
    expect(component.busy).toBe(false);
    api.deleteAiAgent.mockReturnValue(throwError(() => new Error('offline')));
    component.delete();
    expect(component.agents).toEqual([agent]);
    expect(component.error).toContain('nicht gelöscht');
    api.deleteAiAgent.mockReturnValue(of(undefined));
    component.delete();
    expect(component.agents).toEqual([]);
    expect(component.selectedId).toBeNull();
  });
});
