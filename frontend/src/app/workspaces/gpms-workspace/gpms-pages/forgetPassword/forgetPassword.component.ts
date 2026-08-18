import { Component } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';


@Component({
  selector: 'app-forgetPassword',
  imports: [FormsModule],
  templateUrl: './forgetPassword.component.html',
  styleUrls: ['./forgetPassword.component.scss'],
})
export class ForgetPasswordComponent {
  email = '';

  constructor(private http: HttpClient) {}

  forgotPassword() {
    this.http
      .post('/api/forgot-password', {
        email: this.email,
      })
      .subscribe({
        next: () => {
          alert('If the email exists, a reset link has been sent.');
        },
        error: () => {
          alert('Something went wrong.');
        },
      });
  }
}
