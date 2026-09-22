import { Component } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { SoftwareVersionComponent } from '../../../../shared/software-version.component';
import { AuthService } from '../../gpms-services/authService.service';

@Component({
  selector: 'app-forgetPassword',
  imports: [FormsModule, RouterLink, SoftwareVersionComponent],
  templateUrl: './forgetPassword.component.html',
  styleUrls: ['./forgetPassword.component.scss'],
})
export class ForgetPasswordComponent {
  email = '';
  errorMessage = '';
  successMessage = '';
  loading = false;

  constructor(private authService: AuthService) {}

  forgotPassword() {
    this.errorMessage = '';
    this.successMessage = '';
    this.loading = true;
    this.authService.forgotPassword(this.email).subscribe({
      next: (res) => {
        this.loading = false;
        this.email = "";
        this.errorMessage = '';
        this.successMessage = res.message;  
      },
      error: (err) => {
        this.loading = false;
        this.successMessage = '';
        this.errorMessage = err?.error?.message || 'Unable to send a reset link.';
      },
    });
  }
}
