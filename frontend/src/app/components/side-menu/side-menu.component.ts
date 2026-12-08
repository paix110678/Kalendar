import { Component, EventEmitter, Input, Output } from '@angular/core';

export type SideMenuPage = 'Notizen' | 'Einkaufsliste' | 'Rezepte' | 'Schule' | 'Hausaufgabenhilfe' | 'Vokabeltrainer' | 'Sport';

@Component({
  selector: 'app-side-menu',
  standalone: true,
  templateUrl: './side-menu.component.html',
  styleUrl: './side-menu.component.css',
})
export class SideMenuComponent {
  @Input() activePage: SideMenuPage | null = null;
  @Input() showVocabulary = true;
  @Output() pageSelected = new EventEmitter<SideMenuPage>();

  readonly pages: SideMenuPage[] = ['Notizen', 'Einkaufsliste', 'Rezepte', 'Schule', 'Hausaufgabenhilfe', 'Vokabeltrainer', 'Sport'];
}
