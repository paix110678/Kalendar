import { Component, DestroyRef, EventEmitter, Input, OnChanges, Output, SimpleChanges, inject } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AiAgent, ApiService } from '../../../../../services/api.service';
import { AdminEditorActions } from '../../action-footer/action-footer.component';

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
  name = '';
  description = '';
  error = '';
  busy = false;
  private snapshot = '';

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['selectedId']) this.resetForm();
  }

  private formSnapshot(): string {
    return JSON.stringify([this.name, this.description]);
  }

  resetForm(): void {
    const agent = this.agents.find((item) => item.id === this.selectedId);
    this.name = agent?.name ?? '';
    this.description = agent?.system_prompt ?? '';
    this.error = '';
    this.snapshot = this.formSnapshot();
    this.publishActions();
  }

  publishActions(): void {
    this.editorActionsChange.emit({
      dirty: this.formSnapshot() !== this.snapshot,
      canDelete: this.selectedId !== null,
      busy: this.busy,
      save: () => this.save(),
      cancel: () => this.resetForm(),
      delete: () => this.delete(),
    });
  }

  save(): void {
    if (this.busy) return;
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
    if (this.busy || !agent) return;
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
