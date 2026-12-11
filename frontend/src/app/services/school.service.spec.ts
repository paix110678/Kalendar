import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';
import { SchoolService } from './school.service';

describe('SchoolService', () => {
  afterEach(() => TestBed.inject(HttpTestingController).verify());

  it('accepts recognition as a job and retrieves its result separately', () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    const service = TestBed.inject(SchoolService);
    const http = TestBed.inject(HttpTestingController);
    let accepted: unknown;
    service.recognize(10, new File(['photo'], 'zeugnis.jpg', { type: 'image/jpeg' }))
      .subscribe((job) => { accepted = job; });
    const upload = http.expectOne('/api/school/profiles/10/recognize');
    expect(upload.request.method).toBe('POST');
    upload.flush({ job_id: 'report-job', status: 'queued' }, { status: 202, statusText: 'Accepted' });
    expect(accepted).toEqual({ job_id: 'report-job', status: 'queued' });

    let completed: unknown;
    service.recognitionJob(10, 'report-job').subscribe((job) => { completed = job; });
    const poll = http.expectOne('/api/school/profiles/10/recognize/jobs/report-job');
    expect(poll.request.method).toBe('GET');
    poll.flush({
      job_id: 'report-job',
      status: 'complete',
      result: {
        title: 'Halbjahr',
        subjects: [{ name: 'Deutsch', grade: '2' }],
        raw_json: '{"subjects":[{"name":"Deutsch","grade":"2"}]}',
      },
    });
    expect(completed).toEqual({
      job_id: 'report-job',
      status: 'complete',
      result: {
        title: 'Halbjahr',
        subjects: [{ name: 'Deutsch', grade: '2' }],
        raw_json: '{"subjects":[{"name":"Deutsch","grade":"2"}]}',
      },
    });
  });
});
