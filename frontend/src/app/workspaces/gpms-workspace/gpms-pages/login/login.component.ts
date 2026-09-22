import { Component } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { SoftwareVersionComponent } from '../../../../shared/software-version.component';
import { AuthService } from '../../gpms-services/authService.service';

@Component({
  selector: 'app-login',
  imports: [FormsModule, RouterLink, SoftwareVersionComponent],
  templateUrl: './login.component.html',
  styleUrls: ['./login.component.scss'],
})

export class LoginComponent {
  email = '';
  password = '';
  showPassword = false;
  loading = false;
  errorMessage = '';
  readonly isLocal =
    location.hostname === 'localhost' || location.hostname === '127.0.0.1';

  constructor(private authService: AuthService, private router: Router) {}

  togglePasswordVisibility() {
    this.showPassword = !this.showPassword;
  }

  login() {
    this.errorMessage = '';
    this.loading = true;

    this.authService.login(this.email, this.password).subscribe({
      next: (response) => {
        this.router.navigateByUrl(response.user.must_reset_password ? '/account' : '/');
      },

      error: () => {
        this.loading = false;
        this.errorMessage = 'Invalid email or password';
      },
    });
  }
}
