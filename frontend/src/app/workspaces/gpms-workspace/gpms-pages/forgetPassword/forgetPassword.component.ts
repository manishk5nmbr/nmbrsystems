import { Component } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../gpms-services/authService.service';


@Component({
  selector: 'app-forgetPassword',
  imports: [FormsModule],
  templateUrl: './forgetPassword.component.html',
  styleUrls: ['./forgetPassword.component.scss'],
})
export class ForgetPasswordComponent {
  email = '';
  errorMessage = "";

  constructor(private authService: AuthService) {}

  forgotPassword() {
    this.authService.forgotPassword(this.email).subscribe({
      next: () => {
        alert('If the email exists, a reset link has been sent.');
      },
      error: () => {
        alert('Something went wrong.');
      },
    });
  }
}
