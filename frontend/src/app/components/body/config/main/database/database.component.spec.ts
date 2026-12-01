import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiService, DatabaseTableData } from '../../../../../services/api.service';
import { ToastService } from '../../../../../services/toast.service';
import { SessionBoundaryService } from '../../../../../services/session-boundary.service';
import { DatabaseComponent } from './database.component';

describe('DatabaseComponent', () => {
  let fixture: ComponentFixture<DatabaseComponent>;

  const tableData: DatabaseTableData = {
    columns: ['id', 'label'],
    rows: [{ id: 8, label: 'Vorher' }],
    primary_key: ['id'],
    rowid_column: null,
  };
  const getTableData = vi.fn(() => of(tableData));
  const updateTableRow = vi.fn(() => of(undefined));
  const deleteTableRow = vi.fn(() => of(undefined));
  const restoreDatabaseBackupFile = vi.fn(() => of({ accounts_unlinked: 0 }));
  const restoreDatabaseBackup = vi.fn(() => of({ accounts_unlinked: 0 }));

  beforeEach(async () => {
    getTableData.mockClear();
    updateTableRow.mockClear();
    deleteTableRow.mockClear();
    restoreDatabaseBackupFile.mockClear();
    restoreDatabaseBackup.mockClear();
    await TestBed.configureTestingModule({
      imports: [DatabaseComponent],
      providers: [
        {
          provide: ApiService,
          useValue: {
            getDatabaseBackups: vi.fn(() => of({ backups: [], errors: [] })),
            getTableData,
            updateTableRow,
            deleteTableRow,
            restoreDatabaseBackupFile,
            restoreDatabaseBackup,
          },
        },
        { provide: ToastService, useValue: { show: vi.fn() } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(DatabaseComponent);
    fixture.detectChanges();
    await fixture.whenStable();
  });

  it('updates the selected row using its primary key', () => {
    const component = fixture.componentInstance;
    component.openTableContent('categories');
    component.beginRowEdit(0, tableData.rows[0]);
    component.editRowValues['label'] = 'Geändert';

    component.saveRow(0, tableData.rows[0]);

    expect(updateTableRow).toHaveBeenCalledWith(
      'categories',
      { id: 8 },
      { id: 8, label: 'Geändert' },
    );
    expect(component.editingRowIndex).toBeNull();
  });

  it('deletes only the selected row after confirmation', () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const component = fixture.componentInstance;
    component.openTableContent('categories');

    component.deleteRow(0, tableData.rows[0]);

    expect(deleteTableRow).toHaveBeenCalledWith('categories', { id: 8 });
    vi.unstubAllGlobals();
  });

  it('does not restore a file after the account changes, even if it changes back', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const boundary = TestBed.inject(SessionBoundaryService);
    const account = {
      id: 1, family_id: 'a', profile_id: 1, role: 'adult' as const,
      email: '', display_name: '', email_verified: true, is_active: true,
    };
    boundary.setAccount(account);
    let finishReading!: (text: string) => void;
    const file = new File(['{}'], 'backup.json', { type: 'application/json' });
    Object.defineProperty(file, 'text', { value: () => new Promise<string>((resolve) => finishReading = resolve) });
    const input = document.createElement('input');
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });
    const pending = fixture.componentInstance.onBackupFileSelected(event);

    boundary.setAccount({ ...account, id: 2, family_id: 'b' });
    boundary.setAccount(account);
    finishReading('{}');
    await pending;

    expect(restoreDatabaseBackupFile).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it('does not restore a file after the database page is destroyed', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const boundary = TestBed.inject(SessionBoundaryService);
    boundary.setAccount({
      id: 1, family_id: 'a', profile_id: 1, role: 'adult',
      email: '', display_name: '', email_verified: true, is_active: true,
    });
    let finishReading!: (text: string) => void;
    const file = new File(['{}'], 'backup.json', { type: 'application/json' });
    Object.defineProperty(file, 'text', { value: () => new Promise<string>((resolve) => finishReading = resolve) });
    const input = document.createElement('input');
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });
    const pending = fixture.componentInstance.onBackupFileSelected(event);

    fixture.destroy();
    finishReading('{}');
    await pending;

    expect(restoreDatabaseBackupFile).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it('restores a valid selected file while the session remains unchanged', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    vi.useFakeTimers();
    TestBed.inject(SessionBoundaryService).setAccount({
      id: 1, family_id: 'a', profile_id: 1, role: 'adult',
      email: '', display_name: '', email_verified: true, is_active: true,
    });
    const file = new File(['{"version":1}'], 'backup.json', { type: 'application/json' });
    Object.defineProperty(file, 'text', { value: () => Promise.resolve('{"version":1}') });
    const input = document.createElement('input');
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });
    try {
      await fixture.componentInstance.onBackupFileSelected(event);
      expect(restoreDatabaseBackupFile).toHaveBeenCalledWith({ version: 1 });
    } finally {
      vi.clearAllTimers();
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });

  it('cancels the scheduled reload when the account changes after a restore', () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    vi.useFakeTimers();
    const boundary = TestBed.inject(SessionBoundaryService);
    const account = {
      id: 1, family_id: 'a', profile_id: 1, role: 'adult' as const,
      email: '', display_name: '', email_verified: true, is_active: true,
    };
    boundary.setAccount(account);
    try {
      fixture.componentInstance.restoreBackup({ id: 'backup', created_at: '2026-01-01', size_bytes: 10 });
      expect(restoreDatabaseBackup).toHaveBeenCalledOnce();
      const timersBeforeChange = vi.getTimerCount();
      boundary.setAccount({ ...account, id: 2, family_id: 'b' });
      expect(vi.getTimerCount()).toBe(timersBeforeChange - 1);
    } finally {
      vi.clearAllTimers();
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });
});
