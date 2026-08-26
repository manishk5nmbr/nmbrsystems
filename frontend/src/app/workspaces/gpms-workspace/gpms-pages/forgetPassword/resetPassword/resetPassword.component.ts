import { Component } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../../gpms-services/authService.service';

@Component({
  selector: 'app-reset-password',
  imports: [FormsModule],
  templateUrl: './resetPassword.component.html',
  styleUrls: ['./resetPassword.component.scss'],
})

export class ResetPasswordComponent {
  newPassword = '';
  confirmPassword = '';
  uid = '';
  token = '';
  message = '';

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

    this.authService.resetPassword(this.uid, this.token, this.newPassword).subscribe({
      next: () => {
        this.message = 'Password reset successfully';

        setTimeout(() => {
          this.router.navigate(['/login']);
        }, 1500);
      },

      error: (error) => {
        this.message = error.error?.message || 'Unable to reset password';
      },
    });
  }
}
