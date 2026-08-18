import { Component, inject } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Btn } from '../../../../../shared/components/btn/btn';
import { PageHeader } from '../../../../../shared/components/page-header/page-header';

@Component({
  selector: 'app-project-create',
  imports: [ReactiveFormsModule, PageHeader, Btn, RouterLink],
  templateUrl: './project-create.component.html',
  styleUrl: './project-create.component.scss',
})
export class ProjectCreateComponent {
  private readonly fb = inject(FormBuilder);

  protected readonly districtWorks = ['Patna (ULB)', 'PATNA (ELECT)'];
  protected readonly mainCategories = ['A&M', 'Civil', 'Electrical'];
  protected readonly districts = ['PATNA'];
  protected readonly assemblySegments = ['Bakhtiyarpur', 'Phulwari Sharif'];
  protected readonly blocks = ['patna sadar', 'danapur'];
  protected readonly workNames = ['CONSTRUCTION OF HWC', 'ROAD WIDENING PHASE II'];

  protected readonly form = this.fb.group({
    districtWork: ['', Validators.required],
    mainCategory: ['', Validators.required],
    workName: [''],
    projectName: ['', Validators.required],
    taAmount: [null as number | null, [Validators.required, Validators.min(1)]],
    district: ['', Validators.required],
    assemblySegment: [''],
    block: [''],
    villagePanchayat: [''],
    locality: [''],
    gpsAddress: [''],
    latitude: [''],
    longitude: [''],
  });

  protected onSubmit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    console.log('Create project', this.form.value);
  }
}
