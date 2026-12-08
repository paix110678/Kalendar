import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { ApiService } from './api.service';

describe('KI-Agenten API', () => {
  it('uses the agreed family-scoped endpoints and payloads', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const api = TestBed.inject(ApiService);
    const http = TestBed.inject(HttpTestingController);
    const base = window.location.port === '4200'
      ? `${window.location.protocol}//${window.location.hostname}:8000/api/ai-agents`
      : '/api/ai-agents';
    const agent = { id: 8, name: 'Helfer', system_prompt: 'Zeile 1\nZeile 2' };
    const payload = { name: agent.name, system_prompt: agent.system_prompt };

    api.getAiAgents().subscribe((result) => expect(result).toEqual([agent]));
    const list = http.expectOne(base);
    expect(list.request.method).toBe('GET');
    list.flush([agent]);
    api.createAiAgent(payload).subscribe((result) => expect(result).toEqual(agent));
    const create = http.expectOne(base);
    expect(create.request.method).toBe('POST');
    expect(create.request.body).toEqual(payload);
    create.flush(agent);
    api.updateAiAgent(8, payload).subscribe();
    const update = http.expectOne(`${base}/8`);
    expect(update.request.method).toBe('PUT');
    expect(update.request.body).toEqual(payload);
    update.flush(agent);
    api.deleteAiAgent(8).subscribe();
    const remove = http.expectOne(`${base}/8`);
    expect(remove.request.method).toBe('DELETE');
    remove.flush(null, { status: 204, statusText: 'No Content' });
    http.verify();
  });
});
