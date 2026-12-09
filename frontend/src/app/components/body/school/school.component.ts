import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, DestroyRef, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../../services/auth.service';
import { CalendarService, User } from '../../../services/calendar.service';
import { SchoolReport, SchoolService } from '../../../services/school.service';

@Component({
  selector: 'app-school',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './school.component.html',
  styleUrl: './school.component.css',
})
export class SchoolComponent implements OnInit {
  private readonly schoolService = inject(SchoolService);
  private readonly calendarService = inject(CalendarService);
  private readonly authService = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);

  children: User[] = [];
  selectedUserId: number | null = null;
  reports: SchoolReport[] = [];
  loading = false;
  error = '';
  private loadVersion = 0;

  ngOnInit(): void {
    this.calendarService.users$.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((users) => {
      const account = this.authService.currentAccount;
      this.children = users.filter((user) =>
        (user.role === 'child_10' || user.role === 'child_14')
        && (account?.role === 'admin' || account?.role === 'adult'
          || ((account?.role === 'child' || account?.role === 'teen') && account.profile_id === user.id)),
      );
      if (!this.children.some((child) => child.id === this.selectedUserId)) {
        this.selectChild(this.children[0]?.id ?? null);
      }
    });
  }

  get reportsWithGoals(): SchoolReport[] {
    return this.reports.filter((report) => report.subjects.some((subject) => subject.goal.trim().length > 0));
  }

  selectChild(userId: number | null): void {
    this.selectedUserId = userId;
    this.reports = [];
    this.error = '';
    const version = ++this.loadVersion;
    if (userId === null) {
      this.loading = false;
      return;
    }
    this.loading = true;
    this.schoolService.listReports(userId).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (reports) => {
        if (version !== this.loadVersion) return;
        this.reports = reports;
        this.loading = false;
      },
      error: (error: unknown) => {
        if (version !== this.loadVersion) return;
        this.error = this.errorMessage(error, 'Ziele konnten nicht geladen werden.');
        this.loading = false;
      },
    });
  }

  private errorMessage(error: unknown, fallback: string): string {
    console.error(fallback, error);
    return error instanceof HttpErrorResponse && typeof error.error?.detail === 'string'
      ? error.error.detail : fallback;
  }
}
