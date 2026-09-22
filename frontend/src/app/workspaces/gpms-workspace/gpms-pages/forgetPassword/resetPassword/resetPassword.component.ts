import { Component } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { SoftwareVersionComponent } from '../../../../../shared/software-version.component';
import { AuthService } from '../../../gpms-services/authService.service';

@Component({
  selector: 'app-reset-password',
  imports: [FormsModule, RouterLink, SoftwareVersionComponent],
  templateUrl: './resetPassword.component.html',
  styleUrls: ['./resetPassword.component.scss'],
})
export class ResetPasswordComponent {
  newPassword = '';
  confirmPassword = '';
  uid = '';
  token = '';
  message = '';
  loading = false;

  constructor(
    private authService: AuthService,
    private route: ActivatedRoute,
    private router: Router,
  ) {
    this.uid = this.route.snapshot.queryParamMap.get('uid') || '';
    this.token = this.route.snapshot.queryParamMap.get('token') || '';
  }

  resetPassword() {
    if (this.newPassword !== this.confirmPassword) {
      this.message = 'Passwords do not match';
      return;
    }
    if (this.newPassword.length < 8) {
      this.message = 'Password must be at least 8 characters';
      return;
    }

    this.loading = true;
    this.authService.resetPassword(this.uid, this.token, this.newPassword).subscribe({
      next: () => {
        this.message = 'Password reset successfully';
        this.loading = false;
        setTimeout(() => {
          this.router.navigate(['/login']);
        }, 1500);
      },
      error: (error) => {
        this.loading = false;
        this.message = error.error?.message || 'Unable to reset password';
      },
    });
  }
}
