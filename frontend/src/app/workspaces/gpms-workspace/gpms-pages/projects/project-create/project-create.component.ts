import { Component, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { Btn } from '../../../../../shared/components/btn/btn';
import { PageHeader } from '../../../../../shared/components/page-header/page-header';
import { MasterOption, ProjectCreateService } from '../../../gpms-services/project-create.service';

@Component({
  selector: 'app-project-create',
  imports: [ReactiveFormsModule, PageHeader, Btn, RouterLink],
  templateUrl: './project-create.component.html',
  styleUrl: './project-create.component.scss',
})
export class ProjectCreateComponent {
  private readonly fb = inject(FormBuilder);
  private readonly projectService = inject(ProjectCreateService);
  private readonly router = inject(Router);

  protected readonly districtWorks = signal<MasterOption[]>([]);
  protected readonly mainCategories = signal<MasterOption[]>([]);
  protected readonly districts = signal<MasterOption[]>([]);
  protected readonly assemblySegments = signal<MasterOption[]>([]);
  protected readonly blocks = signal<MasterOption[]>([]);
  protected readonly workNames = signal<MasterOption[]>([]);

  protected readonly submitting = signal(false);
  protected readonly errorMessage = signal<string | null>(null);

  protected readonly form = this.fb.group({
    districtWork: ['' as number | '', Validators.required],
    mainCategory: ['' as number | '', Validators.required],
    workName: ['' as number | ''],
    projectName: ['', Validators.required],
    taAmount: [null as number | null, [Validators.required, Validators.min(1)]],
    district: ['' as number | '', Validators.required],
    assemblySegment: ['' as number | ''],
    block: ['' as number | ''],
    villagePanchayat: [''],
    locality: [''],
    gpsAddress: [''],
    latitude: [''],
    longitude: [''],
  });

  constructor() {
    this.projectService.getDistrictWorks().subscribe((res) => this.districtWorks.set(res.district_works));
    this.projectService.getMainCategories().subscribe((res) => this.mainCategories.set(res.main_categories));
    this.projectService.getDistricts().subscribe((res) => this.districts.set(res.districts));
    this.projectService.getAssemblySegments().subscribe((res) => this.assemblySegments.set(res.assembly_segments));
    this.projectService.getBlocks().subscribe((res) => this.blocks.set(res.blocks));
    this.projectService.getWorkNames().subscribe((res) => this.workNames.set(res.work_names));
  }

  protected onSubmit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }

    const v = this.form.getRawValue();
    const payload = {
      district_work_id: v.districtWork as number,
      main_category_id: v.mainCategory as number,
      district_id: v.district as number,
      project_name: v.projectName ?? '',
      ta_amount: v.taAmount as number,
      ...(v.workName ? { work_name_id: v.workName as number } : {}),
      ...(v.assemblySegment ? { assembly_segment_id: v.assemblySegment as number } : {}),
      ...(v.block ? { block_id: v.block as number } : {}),
      ...(v.villagePanchayat ? { village_panchayat: v.villagePanchayat } : {}),
      ...(v.locality ? { locality: v.locality } : {}),
      ...(v.gpsAddress ? { gps_address: v.gpsAddress } : {}),
      ...(v.latitude ? { latitude: v.latitude } : {}),
      ...(v.longitude ? { longitude: v.longitude } : {}),
    };

    this.submitting.set(true);
    this.errorMessage.set(null);
    this.projectService.createProject(payload).subscribe({
      next: () => {
        this.submitting.set(false);
        this.router.navigateByUrl('/projects');
      },
      error: () => {
        this.submitting.set(false);
        this.errorMessage.set('Failed to create project. Please check the form and try again.');
      },
    });
  }
}
