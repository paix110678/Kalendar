import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { SchoolReport, SchoolReportWritePayload, SchoolService } from '../../../../../../services/school.service';
import { MemberCertificatesComponent } from './member-certificates.component';

describe('MemberCertificatesComponent', () => {
  let fixture: ComponentFixture<MemberCertificatesComponent>;
  const legacyReport: SchoolReport = {
    id: 4,
    title: 'Altes Halbjahreszeugnis',
    school_year: 2025,
    semester: 1,
    school_class: '5a',
    recognized_text: '',
    subjects: [{ name: 'Deutsch', grade: '2', goal: 'Mehr lesen' }],
  };
  const listReports = vi.fn(() => of([legacyReport]));
  const createReport = vi.fn((_userId: number, report: SchoolReportWritePayload) => of({ id: 5, ...report }));
  const updateReport = vi.fn((_userId: number, reportId: number, report: SchoolReportWritePayload) =>
    of({ id: reportId, ...report }),
  );
  const recognize = vi.fn(() => of({
    text: 'Schuljahr 2025/2026\n1. Halbjahr\nKlasse: 6b\nDeutsch: 2\nMathematik gut',
  }));

  beforeEach(async () => {
    listReports.mockReset();
    listReports.mockReturnValue(of([legacyReport]));
    createReport.mockClear();
    updateReport.mockClear();
    recognize.mockClear();
    await TestBed.configureTestingModule({
      imports: [MemberCertificatesComponent],
      providers: [{
        provide: SchoolService,
        useValue: { listReports, createReport, updateReport, recognize, deleteReport: vi.fn(() => of(undefined)) },
      }],
    }).compileComponents();
    fixture = TestBed.createComponent(MemberCertificatesComponent);
    fixture.componentRef.setInput('userId', 10);
    fixture.detectChanges();
  });

  it('saves the OCR-derived title, recognized text and subject grades', () => {
    const component = fixture.componentInstance;
    component.newReport();
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Zeugnis Alex 2026';
    component.editing.recognized_text = 'Deutsch: 2';
    component.editing.subjects = [{ name: ' Deutsch ', grade: '2', goal: '' }];
    component.saveReport();

    expect(createReport).toHaveBeenCalledWith(10, {
      title: 'Zeugnis Alex 2026',
      recognized_text: 'Deutsch: 2',
      subjects: [{ name: 'Deutsch', grade: '2', goal: '' }],
    });
    expect(component.editing).toBeNull();
  });

  it('requires a title before saving', () => {
    const component = fixture.componentInstance;
    component.newReport();
    component.saveReport();

    expect(createReport).not.toHaveBeenCalled();
    expect(component.error).toContain('Bitte gib einen Titel an');
  });

  it('requires a subject and grade before saving a certificate', () => {
    const component = fixture.componentInstance;
    component.newReport();
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Zeugnis';
    component.editing.subjects = [{ name: 'Deutsch', grade: ' ', goal: '' }];
    component.saveReport();

    expect(createReport).not.toHaveBeenCalled();
    expect(component.error).toContain('Fach und für jedes Fach eine Zensur');
  });

  it('preserves existing goals when a legacy report is edited in settings', () => {
    const component = fixture.componentInstance;
    component.editReport(legacyReport);
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.title = 'Überarbeitetes Zeugnis';
    component.saveReport();

    expect(updateReport).toHaveBeenCalledWith(10, 4, {
      title: 'Überarbeitetes Zeugnis',
      recognized_text: '',
      subjects: [{ name: 'Deutsch', grade: '2', goal: 'Mehr lesen' }],
    });
  });

  it('uses the first non-empty OCR line as the editable title and suggests subjects', () => {
    const component = fixture.componentInstance;
    component.newReport();
    if (!component.editing) throw new Error('Expected certificate editor');
    component.editing.recognized_text = '\n  Schulzeugnis 2026  \nDeutsch: 2\nMathematik gut';
    component.updateTitleFromText(component.editing.recognized_text);

    expect(component.editing.title).toBe('Schulzeugnis 2026');
    expect(component.subjectSuggestions).toEqual([
      { name: 'Deutsch', grade: '2', goal: '' },
      { name: 'Mathematik', grade: 'gut', goal: '' },
    ]);
  });

  it('fills the title from text recognized in the selected image', () => {
    const component = fixture.componentInstance;
    component.newReport();
    const file = new File(['image'], 'zeugnis.png', { type: 'image/png' });
    const input = document.createElement('input');
    input.type = 'file';
    Object.defineProperty(input, 'files', { value: [file] });
    const event = new Event('change');
    Object.defineProperty(event, 'target', { value: input });

    component.readPhoto(event);

    expect(recognize).toHaveBeenCalledWith(10, file);
    expect(component.editing?.title).toBe('Schuljahr 2025/2026');
    expect(component.editing?.recognized_text).toContain('Klasse: 6b');
  });

  it('shows existing certificates by their saved title in a list', () => {
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Altes Halbjahreszeugnis');
    expect((fixture.nativeElement as HTMLElement).querySelectorAll('.report')).toHaveLength(1);
  });

  it('publishes save and cancel actions to the parent action footer', () => {
    const component = fixture.componentInstance;
    const published: Array<{ dirty: boolean; save(): void; cancel(): void }> = [];
    component.editorActionsChange.subscribe((actions) => published.push(actions));
    component.newReport();

    expect(published[published.length - 1].dirty).toBe(true);
    published[published.length - 1].cancel();
    expect(component.editing).toBeNull();
    expect(published[published.length - 1].dirty).toBe(false);
    expect((fixture.nativeElement as HTMLElement).querySelector('button.primary')).toBeNull();
    expect(Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('button'))
      .map((button) => button.textContent?.trim())).not.toContain('Abbrechen');
  });
});
