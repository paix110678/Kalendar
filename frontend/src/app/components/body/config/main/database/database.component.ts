import { Component, DestroyRef, ElementRef, EventEmitter, Input, OnChanges, OnInit, Output, SimpleChanges, ViewChild, inject, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpErrorResponse } from '@angular/common/http';
import { takeUntil, timer } from 'rxjs';
import { ApiService, DatabaseBackup, DatabaseBackupList, DatabaseTableData } from '../../../../../services/api.service';
import { ToastService } from '../../../../../services/toast.service';
import { SessionBoundaryService } from '../../../../../services/session-boundary.service';
import { AdminEditorActions } from '../../action-footer/action-footer.component';

@Component({
  selector: 'app-database',
  standalone: true,
  imports: [CommonModule, FormsModule],
  // KORREKTUR: Template- und Stylesheet-Pfade präzise auf die eigene Komponente umgestellt!
  templateUrl: './database.component.html',
  styleUrl: './database.component.css',
})
export class DatabaseComponent implements OnInit, OnChanges {
  @ViewChild('backupFileInput') private backupFileInput?: ElementRef<HTMLInputElement>;
  @Input() dbTables: string[] = [];
  @Input() selectedBackupId: string | null = null;
  @Output() backupsChanged = new EventEmitter<DatabaseBackupList>();
  @Output() editorActionsChange = new EventEmitter<AdminEditorActions>();
  @Output() selectedBackupIdChange = new EventEmitter<string | null>();
  
  private apiService = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);
  private readonly toastService = inject(ToastService);
  private readonly sessionBoundary = inject(SessionBoundaryService);
  private readonly destroyRef = inject(DestroyRef);

  public selectedTableName: string | null = null;
  public currentTableColumns: string[] = [];
  public currentTableRows: Array<Record<string, unknown>> = [];
  public currentTablePrimaryKey: string[] = [];
  public currentTableRowidColumn: string | null = null;
  public editingRowIndex: number | null = null;
  public editRowValues: Record<string, unknown> = {};
  public tableLoading = false;
  public rowSaving = false;
  public deletingRowIndex: number | null = null;
  public tableError = '';
  public backups: DatabaseBackup[] = [];
  public backupErrors: Array<{ file: string; error: string }> = [];
  public backupsLoading = false;
  public backupSaving = false;
  public backupDeleting = false;
  public backupUploading = false;
  public restoringBackupId: string | null = null;
  public backupError = '';
  public backupMessage = '';
  private readonly maxBackupFileSize = 50 * 1024 * 1024;

  ngOnInit(): void {
    this.refreshBackups();
    this.publishEditorActions();
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['selectedBackupId']) this.publishEditorActions();
    if (changes['selectedBackupId'] && this.selectedBackupId) {
      this.focusBackup(this.selectedBackupId);
    }
  }

  public refreshBackups(): void {
    this.backupsLoading = true;
    this.backupError = '';
    this.apiService.getDatabaseBackups().subscribe({
      next: (result) => {
        this.backups = result.backups;
        this.backupErrors = result.errors;
        this.backupsLoading = false;
        this.backupsChanged.emit(result);
        this.publishEditorActions();
        this.cdr.markForCheck();
        if (this.selectedBackupId) {
          this.focusBackup(this.selectedBackupId);
        }
      },
      error: (error: unknown) => {
        console.error('Datenbankbackups konnten nicht geladen werden:', error);
        this.backupsLoading = false;
        this.toastService.show(false, 'Backups konnten nicht geladen werden.');
        this.cdr.markForCheck();
      },
    });
  }

  public createBackup(): void {
    this.backupSaving = true;
    this.backupError = '';
    this.backupMessage = '';
    this.publishEditorActions();
    this.apiService.createDatabaseBackup().subscribe({
      next: (backup) => {
        this.backupSaving = false;
        this.backupMessage = `Backup vom ${this.formatBackupDate(backup.created_at)} wurde erstellt.`;
        this.refreshBackups();
        this.publishEditorActions();
        this.cdr.markForCheck();
      },
      error: (error: unknown) => {
        console.error('Datenbankbackup konnte nicht erstellt werden:', error);
        this.backupSaving = false;
        this.backupError = 'Backup konnte nicht erstellt werden.';
        this.publishEditorActions();
        this.cdr.markForCheck();
      },
    });
  }

  public publishEditorActions(): void {
    const selected = this.backups.find((backup) => backup.id === this.selectedBackupId);
    this.editorActionsChange.emit({
      dirty: false,
      canDelete: selected !== undefined,
      showSave: this.selectedBackupId === null,
      showSaveLabel: this.selectedBackupId === null,
      hideSave: selected !== undefined,
      saveLabel: 'Backup erstellen',
      busy: this.backupsLoading || this.backupSaving || this.backupDeleting
        || this.backupUploading || this.restoringBackupId !== null,
      save: () => this.createBackup(),
      cancel: () => this.refreshBackups(),
      delete: () => this.deleteSelectedBackup(),
    });
  }

  private deleteSelectedBackup(): void {
    const selected = this.backups.find((backup) => backup.id === this.selectedBackupId);
    if (!selected || !confirm(`Backup vom ${this.formatBackupDate(selected.created_at)} wirklich löschen?`)) return;
    this.backupError = '';
    this.backupDeleting = true;
    this.publishEditorActions();
    this.apiService.deleteDatabaseBackup(selected.id).subscribe({
      next: () => {
        this.backupDeleting = false;
        this.selectedBackupIdChange.emit(null);
        this.refreshBackups();
      },
      error: (error: unknown) => {
        console.error(`Datenbankbackup ${selected.id} konnte nicht gelöscht werden:`, error);
        this.backupDeleting = false;
        this.backupError = 'Backup konnte nicht gelöscht werden.';
        this.publishEditorActions();
        this.cdr.markForCheck();
      },
    });
  }

  public downloadBackup(backup: DatabaseBackup): void {
    this.backupError = '';
    this.apiService.downloadDatabaseBackup(backup.id).subscribe({
      next: (file) => {
        const url = URL.createObjectURL(file);
        const link = document.createElement('a');
        link.href = url;
        link.download = `${backup.id}.json`;
        link.click();
        URL.revokeObjectURL(url);
      },
      error: (error: unknown) => {
        console.error(`Datenbankbackup ${backup.id} konnte nicht heruntergeladen werden:`, error);
        this.toastService.show(false, 'Backup konnte nicht heruntergeladen werden.');
        this.cdr.markForCheck();
      },
    });
  }

  public restoreBackup(backup: DatabaseBackup): void {
    if (!confirm(
      `Familien-Kalenderdatenbank wirklich mit dem Backup vom ${this.formatBackupDate(backup.created_at)} ersetzen? `
      + 'Login-Konten bleiben erhalten; passende Personenverknüpfungen werden übernommen. '
      + 'Vorher wird ein Wiederherstellungsbackup des aktuellen Stands erstellt.',
    )) {
      return;
    }

    this.restoringBackupId = backup.id;
    this.backupError = '';
    this.backupMessage = '';
    this.apiService.restoreDatabaseBackup(backup.id).subscribe({
      next: (result) => {
        this.backupMessage = this.restoreResultMessage(result.accounts_unlinked);
        this.cdr.markForCheck();
        this.reloadAfterRestore();
      },
      error: (error: unknown) => {
        console.error(`Datenbankbackup ${backup.id} konnte nicht wiederhergestellt werden:`, error);
        this.restoringBackupId = null;
        this.backupError = 'Backup konnte nicht wiederhergestellt werden; die aktuelle Datenbank blieb erhalten.';
        this.cdr.markForCheck();
      },
    });
  }

  public chooseBackupFile(): void {
    this.backupFileInput?.nativeElement.click();
  }

  public async onBackupFileSelected(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    const sessionVersion = this.sessionBoundary.version;
    const isCurrent = () => !this.destroyRef.destroyed
      && this.sessionBoundary.hasAccount && this.sessionBoundary.version === sessionVersion;
    if (!isCurrent()) return;

    this.backupError = '';
    this.backupMessage = '';
    if (!file.name.toLowerCase().endsWith('.json')) {
      this.toastService.show(false, 'Bitte wähle ein JSON-Backup aus der Datenbankverwaltung.');
      return;
    }
    if (file.size > this.maxBackupFileSize) {
      this.toastService.show(false, 'Die Backup-Datei darf höchstens 50 MB groß sein.');
      return;
    }
    if (!confirm(
      `Die Familien-Kalenderdatenbank auf diesem Server wird durch „${file.name}“ ersetzt. `
      + 'Login-Konten bleiben erhalten; passende Personenverknüpfungen werden übernommen. '
      + 'Vorher wird automatisch ein Wiederherstellungsbackup erstellt. Fortfahren?',
    )) {
      return;
    }

    this.backupUploading = true;
    this.publishEditorActions();
    try {
      const text = await file.text();
      if (!isCurrent()) return;
      const payload: unknown = JSON.parse(text);
      this.apiService.restoreDatabaseBackupFile(payload).subscribe({
        next: (result) => {
          this.backupUploading = false;
          this.backupMessage = this.restoreResultMessage(result.accounts_unlinked)
            + ' Das vorherige Server-Backup bleibt zur Wiederherstellung erhalten.';
          this.refreshBackups();
          this.publishEditorActions();
          this.cdr.markForCheck();
          this.reloadAfterRestore();
        },
        error: (error: unknown) => {
          console.error('Datenbankbackup aus Datei konnte nicht wiederhergestellt werden:', error);
          this.backupUploading = false;
          this.backupError = 'Datei konnte nicht eingespielt werden. Die bisherige Datenbank blieb erhalten.';
          this.publishEditorActions();
          this.cdr.markForCheck();
        },
      });
    } catch (error) {
      if (!isCurrent()) return;
      console.error('Datenbankbackup-Datei konnte nicht gelesen werden:', error);
      this.backupUploading = false;
      this.toastService.show(false, 'Die Datei konnte nicht gelesen werden. Bitte wähle ein gültiges JSON-Backup.');
      this.publishEditorActions();
      this.cdr.markForCheck();
    }
  }

  public formatBackupDate(date: string): string {
    const parsedDate = new Date(date);
    return Number.isNaN(parsedDate.getTime())
      ? date
      : new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium', timeStyle: 'short' }).format(parsedDate);
  }

  public formatBackupSize(bytes: number): string {
    return bytes < 1024
      ? `${bytes} B`
      : `${(bytes / 1024).toLocaleString('de-DE', { maximumFractionDigits: 1 })} KB`;
  }

  private restoreResultMessage(unlinkedAccounts: number): string {
    const unlinkMessage = unlinkedAccounts === 0
      ? 'Alle passenden Kontoverknüpfungen wurden übernommen.'
      : `${unlinkedAccounts} Kontoverknüpfung(en) ohne passende Person wurden getrennt; die Personen bleiben erhalten.`;
    return `Familienbackup wiederhergestellt. ${unlinkMessage} Die Anwendung wird neu geladen.`;
  }

  private reloadAfterRestore(): void {
    timer(3000).pipe(takeUntil(this.sessionBoundary.changes$)).subscribe(() => window.location.reload());
  }

  private focusBackup(backupId: string): void {
    window.setTimeout(() => {
      document.getElementById(`database-backup-${backupId}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
  }

  public openTableContent(tableName: string): void {
    this.selectedTableName = tableName;
    this.editingRowIndex = null;
    this.loadTableData();
  }

  public beginRowEdit(index: number, row: Record<string, unknown>): void {
    this.editingRowIndex = index;
    this.editRowValues = Object.fromEntries(
      this.currentTableColumns.map((column) => [column, row[column]]),
    );
    this.tableError = '';
  }

  public cancelRowEdit(): void {
    this.editingRowIndex = null;
    this.editRowValues = {};
    this.tableError = '';
  }

  public isNumericCell(value: unknown): boolean {
    return typeof value === 'number';
  }

  public saveRow(index: number, row: Record<string, unknown>): void {
    const tableName = this.selectedTableName;
    if (!tableName || this.editingRowIndex !== index || this.rowSaving) return;
    this.rowSaving = true;
    this.tableError = '';
    this.apiService.updateTableRow(
      tableName,
      this.rowKey(row),
      this.editRowValues,
    ).subscribe({
      next: () => {
        this.rowSaving = false;
        this.editingRowIndex = null;
        this.editRowValues = {};
        this.toastService.show(true, 'Zeile gespeichert.');
        this.loadTableData();
      },
      error: (error: unknown) => {
        console.error(`Zeile in Tabelle ${tableName} konnte nicht gespeichert werden:`, error);
        this.rowSaving = false;
        this.tableError = this.errorMessage(error, 'Die Zeile konnte nicht gespeichert werden.');
        this.cdr.markForCheck();
      },
    });
  }

  public deleteRow(index: number, row: Record<string, unknown>): void {
    const tableName = this.selectedTableName;
    if (!tableName || this.deletingRowIndex !== null) return;
    if (!confirm('Diese Tabellenzeile wirklich löschen?')) return;
    this.deletingRowIndex = index;
    this.tableError = '';
    this.apiService.deleteTableRow(tableName, this.rowKey(row)).subscribe({
      next: () => {
        this.deletingRowIndex = null;
        if (this.editingRowIndex === index) this.cancelRowEdit();
        this.toastService.show(true, 'Zeile gelöscht.');
        this.loadTableData();
      },
      error: (error: unknown) => {
        console.error(`Zeile in Tabelle ${tableName} konnte nicht gelöscht werden:`, error);
        this.deletingRowIndex = null;
        this.tableError = this.errorMessage(error, 'Die Zeile konnte nicht gelöscht werden.');
        this.cdr.markForCheck();
      },
    });
  }

  private loadTableData(): void {
    const tableName = this.selectedTableName;
    if (!tableName) return;
    this.tableLoading = true;
    this.tableError = '';
    this.apiService.getTableData(tableName).subscribe({
      next: (result: DatabaseTableData) => {
        if (this.selectedTableName !== tableName) return;
        this.currentTableColumns = result.columns;
        this.currentTableRows = result.rows;
        this.currentTablePrimaryKey = result.primary_key;
        this.currentTableRowidColumn = result.rowid_column;
        this.tableLoading = false;
        this.cdr.markForCheck();
      },
      error: (error: unknown) => {
        if (this.selectedTableName !== tableName) return;
        console.error(`Tabelle ${tableName} konnte nicht geladen werden:`, error);
        this.tableLoading = false;
        this.tableError = this.errorMessage(error, 'Tabellenzeilen konnten nicht geladen werden.');
        this.cdr.markForCheck();
      },
    });
  }

  private rowKey(row: Record<string, unknown>): Record<string, unknown> {
    const keyColumns = this.currentTablePrimaryKey.length > 0
      ? this.currentTablePrimaryKey
      : this.currentTableRowidColumn ? [this.currentTableRowidColumn] : [];
    return Object.fromEntries(keyColumns.map((column) => [column, row[column]]));
  }

  private errorMessage(error: unknown, fallback: string): string {
    if (error instanceof HttpErrorResponse && typeof error.error?.detail === 'string') {
      return error.error.detail;
    }
    return fallback;
  }
}
