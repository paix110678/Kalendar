import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

export interface SchoolSubject {
  name: string;
  grade: string;
  goal: string;
}

export interface SchoolReport {
  id: number;
  title: string;
  school_year?: number | null;
  semester?: 1 | 2 | null;
  school_class?: string | null;
  recognized_text: string;
  subjects: SchoolSubject[];
}

export interface SchoolReportRecognition {
  title: string;
  subjects: Array<{ name: string; grade: string | null }>;
  raw_json: string;
  ocr_text: string;
}

export interface SchoolReportRecognitionJob {
  job_id: string;
  status: 'queued' | 'processing' | 'ocr_complete' | 'complete' | 'error';
  result?: SchoolReportRecognition;
  ocr_text?: string;
  error?: string;
}

export type SchoolReportPayload = Omit<SchoolReport, 'id'>;
export type SchoolReportWritePayload = Omit<SchoolReportPayload, 'school_year' | 'semester' | 'school_class'>;

@Injectable({ providedIn: 'root' })
export class SchoolService {
  private readonly http = inject(HttpClient);
  private readonly apiBase = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/school`
    : '/api/school';

  listReports(userId: number): Observable<SchoolReport[]> {
    return this.http.get<SchoolReport[]>(`${this.apiBase}/profiles/${userId}/reports`);
  }

  recognize(userId: number, image: File): Observable<SchoolReportRecognitionJob> {
    return this.http.post<SchoolReportRecognitionJob>(
      `${this.apiBase}/profiles/${userId}/recognize`, image,
      { headers: { 'Content-Type': image.type || 'application/octet-stream' } },
    );
  }

  recognitionJob(userId: number, jobId: string): Observable<SchoolReportRecognitionJob> {
    return this.http.get<SchoolReportRecognitionJob>(
      `${this.apiBase}/profiles/${userId}/recognize/jobs/${encodeURIComponent(jobId)}`,
    );
  }

  analyzeRecognition(userId: number, jobId: string): Observable<SchoolReportRecognitionJob> {
    return this.http.post<SchoolReportRecognitionJob>(
      `${this.apiBase}/profiles/${userId}/recognize/jobs/${encodeURIComponent(jobId)}/analyze`,
      null,
    );
  }

  createReport(userId: number, report: SchoolReportWritePayload): Observable<SchoolReport> {
    return this.http.post<SchoolReport>(`${this.apiBase}/profiles/${userId}/reports`, report);
  }

  updateReport(userId: number, reportId: number, report: SchoolReportWritePayload): Observable<SchoolReport> {
    return this.http.put<SchoolReport>(`${this.apiBase}/profiles/${userId}/reports/${reportId}`, report);
  }

  deleteReport(userId: number, reportId: number): Observable<void> {
    return this.http.delete<void>(`${this.apiBase}/profiles/${userId}/reports/${reportId}`);
  }
}
