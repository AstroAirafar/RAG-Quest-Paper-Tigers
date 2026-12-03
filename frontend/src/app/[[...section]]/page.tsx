import { notFound } from "next/navigation";
import { Dashboard } from "@/components/dashboard";
import { EvidenceExplorer } from "@/components/evidence-explorer";
import { History, Settings } from "@/components/history-settings";
import { Investigation } from "@/components/investigation";
import { EntityGraph } from "@/components/entity-graph";
import { AnalyticsWorkspace } from "@/components/analytics-workspace";

const pages = {
  overview: { title: "Investigation overview", View: Dashboard },
  investigate: { title: "Investigate", View: Investigation },
  evidence: { title: "Evidence explorer", View: EvidenceExplorer },
  graph: { title: "Entity graph", View: EntityGraph },
  analytics: { title: "Structured analytics", View: AnalyticsWorkspace },
  history: { title: "Investigation history", View: History },
  settings: { title: "Settings & service status", View: Settings },
};

type Props = { params: Promise<{ section?: string[] }> };

function pageFor(section?: string[]) {
  if (!section?.length) return pages.overview;
  if (section.length !== 1 || section[0] === "overview" || !Object.hasOwn(pages, section[0])) notFound();
  return pages[section[0] as keyof typeof pages];
}

export function generateStaticParams() {
  return Object.keys(pages).map((page) => ({ section: page === "overview" ? [] : [page] }));
}

export async function generateMetadata({ params }: Props) {
  return { title: pageFor((await params).section).title };
}

export default async function Page({ params }: Props) {
  const { View } = pageFor((await params).section);
  return <View />;
}
