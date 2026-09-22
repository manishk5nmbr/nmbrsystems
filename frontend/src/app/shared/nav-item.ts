export interface NavItem {
  label: string;
  route: string;
  icon: string;
  group?: string;
  module?: string;
  children?: NavItem[];
}
