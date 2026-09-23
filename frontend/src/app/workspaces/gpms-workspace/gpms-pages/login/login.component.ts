import { Component , signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
// import { SoftwareVersionComponent } from '../../../../shared/software-version.component';
import { AuthService } from '../../gpms-services/authService.service';


@Component({
  selector: 'app-login',
  imports: [FormsModule, RouterLink],
  templateUrl: './login.component.html',
  styleUrls: ['./login.component.scss'],
})
export class LoginComponent {
  email = '';
  password = '';

  showPassword = signal(false);
  loading = signal(false);
  errorMessage = signal('');

  readonly isLocal =
    location.hostname === 'localhost' ||
    location.hostname === '127.0.0.1';

  constructor(
    private authService: AuthService,
    private router: Router
  ) {}

  togglePasswordVisibility() {
    this.showPassword.update(value => !value);
  }

  login() {
    this.errorMessage.set('');
    this.loading.set(true);

    this.authService.login(this.email, this.password).subscribe({
      next: (response) => {
        this.loading.set(false);

        this.router.navigateByUrl(
          response.user.must_reset_password ? '/account' : '/'
        );
      },

      error: (error) => {
        this.loading.set(false);

        this.errorMessage.set(
          error?.error?.message || 'Invalid email or password'
        );
      },
    });
  }
}