import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { toastInterceptor } from '../../../../../services/toast.interceptor';
import { ToastService } from '../../../../../services/toast.service';
import { AiAgentsComponent } from './ai-agents.component';

describe('KI-Agenten Lösch-Toast', () => {
  it('cancels without sending a request and deletes after toast confirmation', async () => {
    await TestBed.configureTestingModule({
      imports: [AiAgentsComponent],
      providers: [provideHttpClient(withInterceptors([toastInterceptor])), provideHttpClientTesting()],
    }).compileComponents();
    const fixture = TestBed.createComponent(AiAgentsComponent);
    const agent = { id: 3, name: 'Helfer', system_prompt: 'Prompt' };
    fixture.componentRef.setInput('agents', [agent]);
    fixture.componentRef.setInput('selectedId', 3);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    const toast = TestBed.inject(ToastService);
    let toastId = 0;
    const stateSubscription = toast.state$.subscribe((state) => {
      if (state?.pending) toastId = state.id;
    });
    const url = window.location.port === '4200'
      ? `${window.location.protocol}//${window.location.hostname}:8000/api/ai-agents/3`
      : '/api/ai-agents/3';
    vi.useFakeTimers();
    try {
      fixture.componentInstance.delete();
      expect(fixture.componentInstance.busy).toBe(true);
      expect(toastId).toBeGreaterThan(0);
      http.expectNone(url);
      toast.cancelAction(toastId);
      expect(fixture.componentInstance.busy).toBe(false);
      expect(fixture.componentInstance.error).toBe('');
      expect(fixture.componentInstance.agents).toEqual([agent]);
      vi.advanceTimersByTime(3000);
      http.expectNone(url);

      fixture.componentInstance.delete();
      toast.acknowledge(toastId);
      const request = http.expectOne(url);
      expect(request.request.method).toBe('DELETE');
      request.flush(null, { status: 204, statusText: 'No Content' });
      expect(fixture.componentInstance.agents).toEqual([]);
      expect(fixture.componentInstance.selectedId).toBeNull();
      http.verify();
    } finally {
      fixture.destroy();
      stateSubscription.unsubscribe();
      vi.clearAllTimers();
      vi.useRealTimers();
    }
  });
});
