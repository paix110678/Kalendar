import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';
import { ApiService } from '../../../services/api.service';
import { AuthService } from '../../../services/auth.service';
import { CalendarService } from '../../../services/calendar.service';
import { ToastService } from '../../../services/toast.service';
import { ConfigComponent } from './config.component';
import { AdminNavigationComponent } from './menu/admin-navigation.component';
import { AdminNavigationTreeComponent } from './tree/admin-navigation-tree.component';

describe('KI-Einstellungen navigation', () => {
  it('allows admin and adult, but blocks other roles and retries failed loading', () => {
    const account = { role: 'child' };
    const getAiAgents = vi.fn().mockReturnValueOnce(throwError(() => new Error())).mockReturnValue(of([
      { id: 2, name: 'Agent', system_prompt: 'Prompt' },
    ]));
    TestBed.configureTestingModule({ providers: [
      { provide: ApiService, useValue: { getAiAgents } },
      { provide: AuthService, useValue: { currentAccount: account } },
      { provide: CalendarService, useValue: {} },
      { provide: ToastService, useValue: {} },
    ] });
    const component = new ConfigComponent(
      TestBed.inject(ApiService), TestBed.inject(CalendarService),
      TestBed.inject(AuthService), TestBed.inject(ToastService),
    );
    component.onNavigationAction({ type: 'ai' });
    expect(getAiAgents).not.toHaveBeenCalled();
    account.role = 'adult';
    component.onNavigationAction({ type: 'ai' });
    expect(component.aiAgentsError).toContain('nicht geladen');
    component.onNavigationAction({ type: 'refreshAiAgents' });
    expect(component.aiAgents[0].name).toBe('Agent');
    component.onNavigationAction({ type: 'aiAgent', id: 2 });
    expect(component.selectedAiAgentId).toBe(2);
    account.role = 'admin';
    expect(component.canManageAi).toBe(true);
  });

  it('shows the KI menu only with permission and emits tree selections', async () => {
    await TestBed.configureTestingModule({ imports: [AdminNavigationComponent, AdminNavigationTreeComponent] }).compileComponents();
    const menu = TestBed.createComponent(AdminNavigationComponent);
    menu.detectChanges();
    expect((menu.nativeElement as HTMLElement).textContent).not.toContain('✨ KI');
    menu.componentRef.setInput('canManageAi', true);
    menu.detectChanges();
    expect((menu.nativeElement as HTMLElement).textContent).toContain('✨ KI');
    const tree = TestBed.createComponent(AdminNavigationTreeComponent);
    tree.componentRef.setInput('activeTab', 'ai');
    tree.componentRef.setInput('aiAgents', [{ id: 2, name: 'Agent', system_prompt: 'Prompt' }]);
    tree.detectChanges();
    const actions: unknown[] = [];
    tree.componentInstance.action.subscribe((action) => actions.push(action));
    const buttons = tree.nativeElement.querySelectorAll('button') as NodeListOf<HTMLButtonElement>;
    buttons[1].click();
    expect(actions).toEqual([{ type: 'aiAgent', id: 2, categoryId: undefined }]);
  });

  it('uses the existing unsaved-changes warning before changing agents', () => {
    let confirmNavigation = () => {};
    TestBed.configureTestingModule({ providers: [
      { provide: ApiService, useValue: {} },
      { provide: AuthService, useValue: { currentAccount: { role: 'adult' } } },
      { provide: CalendarService, useValue: {} },
      { provide: ToastService, useValue: {
        beginWarning: (_message: string, _delay: number, confirm: () => void) => {
          confirmNavigation = confirm;
          return 1;
        },
      } },
    ] });
    const component = new ConfigComponent(
      TestBed.inject(ApiService), TestBed.inject(CalendarService),
      TestBed.inject(AuthService), TestBed.inject(ToastService),
    );
    component.activeTab = 'ai';
    const cancel = vi.fn();
    component.editorActions = { dirty: true, canDelete: false, save: () => {}, cancel };
    component.onNavigationAction({ type: 'aiAgent', id: 2 });
    expect(component.selectedAiAgentId).toBeNull();
    confirmNavigation();
    expect(cancel).toHaveBeenCalled();
    expect(component.selectedAiAgentId).toBe(2);
  });
});
