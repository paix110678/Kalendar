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

export interface SchoolReportSystemMetrics {
  cpu_percent: number;
  cpu_temp_c: number | null;
  ram_total_mb: number;
  ram_used_mb: number;
  ram_available_mb: number;
  swap_used_mb: number;
}

export interface SchoolReportTelemetry {
  total_backend_duration_s: number;
  image_prep_duration_s: number;
  ollama_total_s: number | null;
  ollama_model_load_s: number | null;
  ollama_vision_prompt_eval_s: number | null;
  prompt_eval_count: number | null;
  ollama_text_gen_s: number | null;
  eval_count: number | null;
  tokens_per_second: number | null;
  system_before: SchoolReportSystemMetrics;
  system_after: SchoolReportSystemMetrics;
  image_dimensions: { width_px: number; height_px: number; size_kb: number };
  model: string;
  options: Record<string, number>;
}

export interface SchoolReportRecognition {
  title: string | null;
  subjects: Array<{ name: string; grade: string | null }>;
  raw_json: string;
  duration_ms?: number;
  telemetry?: SchoolReportTelemetry;
}

export type SchoolReportRecognitionMethod = 'ai' | 'ocr';

export interface SchoolReportRecognitionJob {
  job_id: string;
  status: 'queued' | 'processing' | 'complete' | 'error';
  result?: SchoolReportRecognition;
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
  private readonly zeugnisApiBase = window.location.port === '4200'
    ? `${window.location.protocol}//${window.location.hostname}:8000/api/zeugnis`
    : '/api/zeugnis';

  warmupCertificateModel(): Observable<{ status: string }> {
    return this.http.post<{ status: string }>(`${this.zeugnisApiBase}/warmup`, {});
  }

  listReports(userId: number): Observable<SchoolReport[]> {
    return this.http.get<SchoolReport[]>(`${this.apiBase}/profiles/${userId}/reports`);
  }

  recognize(
    userId: number,
    image: File,
    method: SchoolReportRecognitionMethod = 'ocr',
  ): Observable<SchoolReportRecognitionJob> {
    return this.http.post<SchoolReportRecognitionJob>(
      `${this.apiBase}/profiles/${userId}/recognize`, image,
      {
        headers: { 'Content-Type': image.type || 'application/octet-stream' },
        params: { method },
      },
    );
  }

  recognitionJob(userId: number, jobId: string): Observable<SchoolReportRecognitionJob> {
    return this.http.get<SchoolReportRecognitionJob>(
      `${this.apiBase}/profiles/${userId}/recognize/jobs/${encodeURIComponent(jobId)}`,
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
