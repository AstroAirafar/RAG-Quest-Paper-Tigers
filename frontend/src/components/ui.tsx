import { Activity, AlertCircle, BookOpen, Database, FileText, Hash, Mail, Paperclip, Radio, Users, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

const sourceIcons: Record<string, LucideIcon> = {
  attachment: Paperclip, dataset_readme: BookOpen, document: FileText, email: Mail,
  log: Activity, slack: Hash, slack_channel: Hash, slack_user: Users, sql: Database,
};

export function SourceIcon({ type }: { type?: string }) {
  const Icon = sourceIcons[type ?? ""] ?? FileText;
  return <Icon size={17} aria-hidden="true" />;
}

export function Status({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "good" | "warn" | "bad" }) {
  return <span className={`status status-${tone}`}><span aria-hidden="true" />{children}</span>;
}

export function PageHeading({ title, description, actions }: { title: string; description: string; actions?: ReactNode }) {
  return <div className="page-heading"><div><h1>{title}</h1><p>{description}</p></div>{actions}</div>;
}

export function Empty({ title, children, icon: Icon = Radio }: { title: string; children: ReactNode; icon?: LucideIcon }) {
  return <div className="empty"><span className="icon-tile"><Icon size={21} aria-hidden="true" /></span><h2>{title}</h2>{children}</div>;
}

export function Alert({ children }: { children: ReactNode }) {
  return <div className="alert" role="alert"><AlertCircle size={18} aria-hidden="true" /><div>{children}</div></div>;
}
