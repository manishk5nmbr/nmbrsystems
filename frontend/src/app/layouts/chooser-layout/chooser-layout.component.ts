import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink, RouterOutlet } from '@angular/router';
import { UserMenuComponent } from '../user-menu/user-menu.component';

@Component({
  selector: 'app-chooser-layout',
  imports: [RouterOutlet, RouterLink, UserMenuComponent],
  templateUrl: './chooser-layout.component.html',
  styleUrl: './chooser-layout.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ChooserLayoutComponent {}
