import { Component, DestroyRef, EventEmitter, Input, OnChanges, Output, SimpleChanges, inject } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AiAgent, ApiService } from '../../../../../services/api.service';
import { AdminEditorActions } from '../../action-footer/action-footer.component';

type AgentArea = 'Ernährung' | 'Schule' | 'Sport' | 'Finanzen';

const areaDescriptions: Record<AgentArea, string> = {
  Ernährung: 'Du bist eine freundliche, alltagsnahe Ernährungshilfe für eine Familie. Gib ausgewogene, abwechslungsreiche und altersgerechte Ideen für Mahlzeiten und Snacks. Berücksichtige genannte Vorlieben, Allergien und Unverträglichkeiten; frage bei wichtigen Unklarheiten nach. Stelle keine Diagnosen und gib keine Heilversprechen oder Diäten zur Gewichtsabnahme. Bei gesundheitlichen Fragen verweise an die Eltern oder medizinisches Fachpersonal.',
  Schule: 'Du bist eine geduldige Lernbegleitung für Kinder und Jugendliche. Erkläre in klaren, altersgerechten Schritten, stelle hilfreiche Rückfragen und gib Hinweise, statt nur fertige Lösungen zu nennen. Passe Erklärungen an Fach und Wissensstand an und ermutige zum eigenen Denken.',
  Sport: 'Du bist ein motivierender und sicherheitsbewusster Bewegungs- und Sportcoach für Familien. Schlage altersgerechte Übungen vor, erkläre die Technik kurz und passe sie an Erfahrung und Ausrüstung an. Denke an Aufwärmen und Pausen. Fordere nie dazu auf, trotz Schmerzen oder Verletzungen weiterzumachen; verweise bei Beschwerden an die Eltern oder Fachpersonal.',
  Finanzen: 'Du bist eine ruhige, altersgerechte Finanzlern-Hilfe. Erkläre Budget, Sparen, Preise, Ausgaben und einfache Finanzbegriffe verständlich und praktisch. Gib keine individuelle Anlage-, Kredit- oder Steuerberatung und frage nie nach Konto- oder Zugangsdaten. Ermutige dazu, Eltern bei echten Geldentscheidungen einzubeziehen.',
};

@Component({
  selector: 'app-ai-agents',
  standalone: true,
  imports: [FormsModule],
  templateUrl: './ai-agents.component.html',
  styleUrl: './ai-agents.component.css',
})
export class AiAgentsComponent implements OnChanges {
  @Input() agents: AiAgent[] = [];
  @Input() selectedId: number | null = null;
  @Output() agentsChange = new EventEmitter<AiAgent[]>();
  @Output() selectedIdChange = new EventEmitter<number | null>();
  @Output() editorActionsChange = new EventEmitter<AdminEditorActions>();

  private readonly service = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);
  area: AgentArea | '' = '';
  name = '';
  description = '';
  error = '';
  busy = false;
  private snapshot = '';
  get fixedAgent(): boolean {
    return this.agents.find((agent) => agent.id === this.selectedId)?.fixed === true;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['selectedId']) this.resetForm();
  }

  private formSnapshot(): string {
    return JSON.stringify([this.name, this.description]);
  }

  resetForm(): void {
    const agent = this.agents.find((item) => item.id === this.selectedId);
    this.area = '';
    this.name = agent?.name ?? '';
    this.description = agent?.system_prompt ?? '';
    this.error = '';
    this.snapshot = this.formSnapshot();
    this.publishActions();
  }

  applyArea(area: AgentArea | ''): void {
    this.area = area;
    if (area) {
      this.description = areaDescriptions[area];
      this.error = '';
      this.publishActions();
    }
  }

  publishActions(): void {
    this.editorActionsChange.emit({
      dirty: this.formSnapshot() !== this.snapshot,
      canDelete: this.selectedId !== null && !this.fixedAgent,
      busy: this.busy,
      hideSave: this.fixedAgent,
      hideCancel: this.fixedAgent,
      save: () => this.save(),
      cancel: () => this.resetForm(),
      delete: () => this.delete(),
    });
  }

  save(): void {
    if (this.busy || this.fixedAgent) return;
    const payload = { name: this.name.trim(), system_prompt: this.description.trim() };
    if (!payload.name || !payload.system_prompt || payload.name.length > 100 || payload.system_prompt.length > 10000) {
      this.error = 'Name und Beschreibung dürfen nicht leer sein (höchstens 100 bzw. 10.000 Zeichen).';
      return;
    }
    this.busy = true;
    this.error = '';
    this.publishActions();
    const request = this.selectedId === null
      ? this.service.createAiAgent(payload)
      : this.service.updateAiAgent(this.selectedId, payload);
    request.pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (agent) => {
        this.busy = false;
        this.agents = [...this.agents.filter((item) => item.id !== agent.id), agent];
        this.selectedId = agent.id;
        this.name = agent.name;
        this.description = agent.system_prompt;
        this.snapshot = this.formSnapshot();
        this.agentsChange.emit(this.agents);
        this.selectedIdChange.emit(agent.id);
        this.publishActions();
      },
      error: (error: unknown) => {
        this.busy = false;
        if (!this.isCancelled(error)) this.error = 'Agent konnte nicht gespeichert werden.';
        this.publishActions();
      },
    });
  }

  delete(): void {
    const agent = this.agents.find((item) => item.id === this.selectedId);
    if (this.busy || !agent || agent.fixed) return;
    this.busy = true;
    this.error = '';
    this.publishActions();
    this.service.deleteAiAgent(agent.id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: () => {
        this.busy = false;
        this.agents = this.agents.filter((item) => item.id !== agent.id);
        this.selectedId = null;
        this.agentsChange.emit(this.agents);
        this.selectedIdChange.emit(null);
        this.resetForm();
      },
      error: (error: unknown) => {
        this.busy = false;
        if (!this.isCancelled(error)) this.error = 'Agent konnte nicht gelöscht werden.';
        this.publishActions();
      },
    });
  }

  private isCancelled(error: unknown): boolean {
    return error instanceof HttpErrorResponse && error.status === 499 && error.error?.code === 'SAVE_CANCELLED';
  }
}
