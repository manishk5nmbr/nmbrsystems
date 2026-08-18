import { Component } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../gpms-services/authService.service';

@Component({
  selector: 'app-login',
  imports: [FormsModule],
  templateUrl: './login.component.html',
  styleUrls: ['./login.component.scss'],
})
export class LoginComponent {
  email = '';
  password = '';
  errorMessage = '';


  constructor(private authService: AuthService) {}

  login() {
    this.authService.login(this.email, this.password).subscribe({
      next: (response: any) => {
        localStorage.setItem('token', response.token);
        console.log('Login successful');
      },

      error: (error) => {
        this.errorMessage = 'Invalid email or password';
      },
    });
  }

  /*goToLogin() {
    this.router.navigate(['/login']);
  }*/
}
