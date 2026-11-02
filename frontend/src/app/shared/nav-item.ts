export interface NavItem {
  label: string;
  route: string;
  icon: string;
  group?: string;
  module?: string;
  children?: NavItem[];
  /** A parent with children whose own label also opens `route` (the chevron toggles the children). */
  linkable?: boolean;
}
