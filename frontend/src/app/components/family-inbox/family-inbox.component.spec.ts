import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { throwError } from 'rxjs';
import { HttpErrorResponse } from '@angular/common/http';
import { VocabularyService } from '../../services/vocabulary.service';
import { FamilyInboxComponent } from './family-inbox.component';

describe('FamilyInboxComponent', () => {
  const message = {
    id: 2, profile_id: 10, profile_name: 'Kind', title: 'Übung', body: 'Fertig',
    created_at: '2026-01-01T10:00:00Z', acknowledged_at: null, attempt_id: 3, has_photo: true,
  };

  it('loads all pages and confirms only after the server responds', () => {
    TestBed.configureTestingModule({
      imports: [FamilyInboxComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(FamilyInboxComponent);
    const component = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    component.refresh();
    const first = http.expectOne((request) => request.url.endsWith('/api/messages'));
    first.flush({ items: [message], next_cursor: 2, open_count: 2 });
    const second = http.expectOne((request) => request.params.get('cursor') === '2');
    second.flush({ items: [{ ...message, id: 1 }], next_cursor: null, open_count: 2 });
    expect(component.items.map((item) => item.id)).toEqual([2, 1]);
    component.acknowledge(component.items[0]);
    const acknowledge = http.expectOne((request) => request.url.endsWith('/2/acknowledge'));
    expect(component.items.length).toBe(2);
    acknowledge.flush(null, { status: 204, statusText: 'No Content' });
    http.expectOne((request) => request.url.endsWith('/api/messages')).flush({
      items: [{ ...message, id: 1 }], next_cursor: null, open_count: 1,
    });
    expect(component.items.map((item) => item.id)).toEqual([1]);
    fixture.destroy();
    http.verify();
  });

  it('opens the inbox automatically when the first load finds open messages', () => {
    TestBed.configureTestingModule({
      imports: [FamilyInboxComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(FamilyInboxComponent);
    fixture.componentInstance.refresh();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne((request) => request.url.endsWith('/api/messages')).flush({
      items: [message], next_cursor: null, open_count: 1,
    });
    expect(fixture.componentInstance.expanded).toBe(true);
    fixture.destroy();
    http.verify();
  });

  it('reports load, confirmation and expired photo errors and cancels requests on destruction', () => {
    const photo = vi.fn(() => throwError(() => new HttpErrorResponse({ status: 404 })));
    TestBed.configureTestingModule({
      imports: [FamilyInboxComponent],
      providers: [
        provideHttpClient(), provideHttpClientTesting(),
        { provide: VocabularyService, useValue: { photo } },
      ],
    });
    const fixture = TestBed.createComponent(FamilyInboxComponent);
    const component = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    component.refresh();
    http.expectOne((request) => request.url.endsWith('/api/messages')).flush('offline', {
      status: 503, statusText: 'Unavailable',
    });
    expect(component.error).toContain('nicht geladen');
    component.refresh();
    http.expectOne((request) => request.url.endsWith('/api/messages')).flush({
      items: [message], next_cursor: null, open_count: 1,
    });
    component.openPhoto(component.items[0]);
    expect(component.photoError).toContain('nicht mehr verfügbar');
    component.acknowledge(component.items[0]);
    http.expectOne((request) => request.url.endsWith('/acknowledge')).flush('offline', {
      status: 503, statusText: 'Unavailable',
    });
    expect(component.error).toContain('nicht bestätigt');
    expect(component.items.length).toBe(1);
    component.refresh();
    const pending = http.expectOne((request) => request.url.endsWith('/api/messages'));
    fixture.destroy();
    expect(pending.cancelled).toBe(true);
    http.verify();
  });
});
