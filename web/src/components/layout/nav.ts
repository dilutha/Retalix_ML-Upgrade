import {
  Activity, BrainCircuit, ClipboardCheck, LayoutDashboard, LibraryBig, type LucideIcon, ShieldCheck, Target,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  permission?: string;
  group: "Insights" | "Operations" | "Machine learning" | "Administration";
}

export const NAV: NavItem[] = [
  { href: "/dashboard", label: "Executive dashboard", icon: LayoutDashboard, group: "Insights" },
  { href: "/catalogue", label: "Catalogue explorer", icon: LibraryBig, group: "Insights" },
  { href: "/risk", label: "Product risk", icon: Target, group: "Insights" },
  { href: "/reviews", label: "Review centre", icon: ClipboardCheck, group: "Operations" },
  { href: "/models", label: "Model intelligence", icon: BrainCircuit, group: "Machine learning" },
  { href: "/monitoring", label: "MLOps monitoring", icon: Activity, permission: "monitoring:read", group: "Machine learning" },
  { href: "/admin", label: "Administration", icon: ShieldCheck, permission: "admin:users", group: "Administration" },
];

export const TITLES: Record<string, string> = Object.fromEntries(NAV.map((n) => [n.href.slice(1), n.label]));
