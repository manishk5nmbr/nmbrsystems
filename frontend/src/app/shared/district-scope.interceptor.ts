import { HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { DistrictScopeService } from '../workspaces/reports-workspace/reports-services/district-scope.service';

export const districtScopeInterceptor: HttpInterceptorFn = (req, next) => {
  if (!req.url.includes('/api/app/report-gen/')) {
    return next(req);
  }
  const scope = inject(DistrictScopeService);
  const id = scope.selectedId();
  if (id == null || req.params.has('scope_district')) {
    return next(req);
  }
  return next(req.clone({ params: req.params.set('scope_district', String(id)) }));
};
