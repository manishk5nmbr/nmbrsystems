import { Component } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { ActivatedRoute, Router } from '@angular/router';
import { FormsModule } from '@angular/forms';

@Component({
  selector: 'app-reset-password',
  templateUrl: './resetPassword.component.html',
  imports: [FormsModule],
})
export class ResetPasswordComponent {
  newPassword = '';
  confirmPassword = '';
  token = '';
  message = '';

  constructor(
    private http: HttpClient,
    private route: ActivatedRoute,
    private router: Router,
  ) {
    this.token = this.route.snapshot.queryParamMap.get('token') || '';
  }

  resetPassword() {
    if (this.newPassword !== this.confirmPassword) {
      this.message = 'Passwords do not match';
      return;
    }

    this.http
      .post('/api/reset-password/', {
        token: this.token,
        password: this.newPassword,
      })
      .subscribe({
        next: (response: any) => {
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
