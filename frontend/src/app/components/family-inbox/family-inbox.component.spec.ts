import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { FamilyInboxComponent } from './family-inbox.component';

describe('FamilyInboxComponent', () => {
  it('shows an envelope with a circular unread count and emits a page-open request', () => {
    TestBed.configureTestingModule({
      imports: [FamilyInboxComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(FamilyInboxComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    let opened = false;
    component.inboxOpened.subscribe(() => { opened = true; });

    fixture.nativeElement.querySelector('.inbox-toggle').click();
    expect(opened).toBe(true);
    expect(fixture.nativeElement.querySelector('.inbox-toggle svg')).not.toBeNull();

    component.refresh();
    const request = http.expectOne((req) =>
      req.url.endsWith('/api/messages') && req.params.get('limit') === '1' && req.params.get('status') === 'open');
    request.flush({ open_count: 7 });
    fixture.detectChanges();

    const badge = fixture.nativeElement.querySelector('.inbox-count') as HTMLElement;
    expect(badge.textContent.trim()).toBe('7');
    expect(fixture.nativeElement.querySelector('.inbox-toggle').getAttribute('aria-label'))
      .toContain('7 offene Nachrichten');
    fixture.destroy();
    http.verify({ ignoreCancelled: true });
  });

  it('exposes count-loading errors through the button title and accessible label', () => {
    TestBed.configureTestingModule({
      imports: [FamilyInboxComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(FamilyInboxComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    fixture.componentInstance.refresh();
    http.expectOne((req) => req.url.endsWith('/api/messages')).flush('offline', {
      status: 503,
      statusText: 'Unavailable',
    });
    fixture.detectChanges();

    const button = fixture.nativeElement.querySelector('.inbox-toggle') as HTMLButtonElement;
    expect(button.title).toContain('konnte nicht geladen werden');
    expect(button.getAttribute('aria-label')).toContain('konnte nicht geladen werden');
    fixture.destroy();
    http.verify({ ignoreCancelled: true });
  });
});
