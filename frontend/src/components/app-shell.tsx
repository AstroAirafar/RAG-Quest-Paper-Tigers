"use client";

import { Activity, ChartNoAxesCombined, Clock3, Database, LayoutDashboard, Network, ScanSearch, Settings2, SquarePen } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { EvidenceDrawer } from "./evidence-drawer";
import { Status } from "./ui";
import { useWorkspace } from "./workspace-context";

const navigation = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/investigate", label: "Investigate", icon: ScanSearch },
  { href: "/evidence", label: "Evidence explorer", icon: Database },
  { href: "/graph", label: "Entity graph", icon: Network },
  { href: "/analytics", label: "Analytics", icon: ChartNoAxesCombined },
  { href: "/history", label: "History", icon: Clock3 },
  { href: "/settings", label: "Settings", icon: Settings2 },
] as const;

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { service, evidence, startNew } = useWorkspace();
  const current = navigation.find((item) => item.href === pathname);
  const health = service.health;

  return <div className="shell">
    <a className="skip" href="#main">Skip to content</a>
    <aside className="sidebar">
      <Link className="brand" href="/" aria-label="NexusTrace overview">
        <span className="brand-mark"><ScanSearch size={22} strokeWidth={2.1} aria-hidden="true" /></span>
        <span><strong>NexusTrace</strong><small>Team Paper Tigers</small></span>
      </Link>
      <Link className="button button-new" href="/investigate" onClick={() => startNew()}>
        <SquarePen size={17} aria-hidden="true" /> New investigation
      </Link>
      <nav className="navigation" aria-label="Workspace navigation">
        <span className="sidebar-label">Workspace</span>
        {navigation.map(({ href, label, icon: Icon }) => <Link key={href} href={href} title={label}
          aria-current={pathname === href ? "page" : undefined} className="nav-link">
          <Icon size={18} aria-hidden="true" /><span>{label}</span>
        </Link>)}
      </nav>
      <div className="sidebar-foot"><Activity size={17} aria-hidden="true" /><div><strong>Local workspace</strong>
        <span>Loopback connection</span></div></div>
    </aside>
    <div className="main-shell">
      <header className="topbar">
        <div className="breadcrumbs"><span>Workspace</span><span aria-hidden="true">/</span><strong>{current?.label ?? "NexusTrace"}</strong></div>
        <Link href="/settings" className="service-link" aria-label="View service status">
          <Status tone={health?.status === "ok" ? "good" : health ? "warn" : service.loading ? "neutral" : "bad"}>
            {health?.status === "ok" ? "Service ready" : health ? "Service degraded" : service.loading ? "Checking service" : "Service offline"}
          </Status>
        </Link>
      </header>
      <main className="content" id="main" tabIndex={-1}>{children}</main>
    </div>
    {evidence && <EvidenceDrawer key={evidence.evidence_id} selection={evidence} />}
  </div>;
}
