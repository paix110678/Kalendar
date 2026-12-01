import { Component, EventEmitter, Input, OnChanges, Output, SimpleChanges, inject } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { CalendarService, User } from '../../../../../services/calendar.service';
import { ToastService } from '../../../../../services/toast.service';
import { MemberDetailsComponent } from './member-details/member-details.component';
import { AdminEditorActions } from '../../action-footer/action-footer.component';

@Component({
  selector: 'app-users',
  standalone: true,
  imports: [CommonModule, FormsModule, MemberDetailsComponent],
  templateUrl: './users.component.html',
  styleUrl: './users.component.css',
})
export class UsersComponent implements OnChanges {
  @Input() activeUsers: User[] = [];
  @Input() selectedUserId: number | null = null;
  @Output() memberClosed = new EventEmitter<void>();
  @Output() editorActionsChange = new EventEmitter<AdminEditorActions>();
  private calendarService = inject(CalendarService);
  private readonly toastService = inject(ToastService);
  public saving = false;
  public userActionError = '';
  private memberActions: AdminEditorActions | null = null;

  public createUserName = '';
  public createUserGroup: 'adult' | 'child' = 'child';

  get selectedUser(): User | undefined {
    return this.activeUsers.find(user => user.id === this.selectedUserId);
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['selectedUserId']) this.memberActions = null;
    if (changes['selectedUserId'] || changes['activeUsers']) this.publishEditorActions();
  }

  submitNewUser(): void {
    const name = this.createUserName.trim();
    if (!name) {
      this.userActionError = 'Bitte einen Namen eingeben.';
      this.toastService.show(false, this.userActionError);
      return;
    }
    const finalRole = this.createUserGroup === 'adult' ? 'adult' : 'child_10';
    this.saving = true;
    this.userActionError = '';
    this.publishEditorActions();
    this.calendarService.addUser(name, finalRole, '#228be6').subscribe({
      next: () => {
        this.createUserName = '';
        this.saving = false;
        this.publishEditorActions();
      },
      error: (error: unknown) => {
        console.error('Familienmitglied konnte nicht hinzugefügt werden:', error);
        this.userActionError = 'Familienmitglied konnte nicht hinzugefügt werden.';
        this.saving = false;
        this.publishEditorActions();
      },
    });
  }

  publishEditorActions(): void {
    if (this.selectedUser) {
      if (this.memberActions) this.onMemberActionsChanged(this.memberActions);
      return;
    }
    this.editorActionsChange.emit({
      dirty: this.createUserName.trim() !== '' || this.createUserGroup !== 'child',
      canDelete: false,
      busy: this.saving,
      save: () => this.submitNewUser(),
      cancel: () => {
        this.createUserName = '';
        this.createUserGroup = 'child';
        this.userActionError = '';
        this.publishEditorActions();
      },
    });
  }

  deleteUser(userId: number): void {
    if (this.saving) return;
    this.saving = true;
    this.userActionError = '';
    this.publishEditorActions();
    this.calendarService.deleteUser(userId).subscribe({
      next: () => {
        this.saving = false;
        this.memberClosed.emit();
      },
      error: (error: unknown) => {
        this.saving = false;
        if (error instanceof HttpErrorResponse && error.status === 499 && error.error?.code === 'SAVE_CANCELLED') {
          this.publishEditorActions();
          return;
        }
        console.error(`Familienmitglied ${userId} konnte nicht gelöscht werden:`, error);
        this.userActionError = 'Familienmitglied konnte nicht gelöscht werden.';
        this.publishEditorActions();
      },
    });
  }

  onMemberActionsChanged(actions: AdminEditorActions): void {
    this.memberActions = actions;
    const user = this.selectedUser;
    this.editorActionsChange.emit({
      ...actions,
      busy: actions.busy || this.saving,
      canDelete: actions.canDelete || user !== undefined,
      delete: actions.canDelete
        ? actions.delete
        : () => {
          if (user) this.deleteUser(user.id);
        },
    });
  }
}
