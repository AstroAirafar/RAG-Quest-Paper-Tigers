"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import type { Content } from "pdfmake/interfaces";
import type { InvestigationResult } from "@/lib/contracts";
import { markdownReport, reportSections } from "@/lib/report";
import { Alert } from "./ui";

function download(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ReportExports({ result }: { result: InvestigationResult }) {
  const [pdfBusy, setPdfBusy] = useState(false);
  const [error, setError] = useState("");

  async function exportPdf() {
    setPdfBusy(true);
    setError("");
    try {
      const [{ default: pdf }, { default: fonts }] = await Promise.all([
        import("pdfmake/build/pdfmake"), import("pdfmake/build/vfs_fonts"),
      ]);
      const content: Content[] = [{ text: "NexusTrace investigation report", style: "title" }];
      for (const section of reportSections(result)) {
        content.push({ text: section.title, style: "heading", headlineLevel: 1 });
        if (!section.entries.length) content.push({ text: "No entries in the investigation response.", style: "body" });
        for (const entry of section.entries) {
          const parts: Content[] = [];
          if (entry.text) parts.push({ text: entry.text, style: "body" });
          if (entry.refs?.length) parts.push({ text: entry.refs.map((ref) => ref.citation).join("  "), style: "citation" });
          if (parts.length && entry.text.length <= 640 && (entry.refs?.length ?? 0) <= 6) {
            content.push({ stack: parts, unbreakable: true });
          } else {
            content.push(...parts);
          }
        }
      }
      const document = pdf.createPdf({
        info: { title: "NexusTrace investigation report", author: "NexusTrace" },
        pageSize: "A4", pageMargins: [44, 45, 44, 42], content,
        pageBreakBefore: (current, following) => current.headlineLevel === 1 && following.length === 0,
        footer: (page, pages) => ({ text: `${page} / ${pages}`, alignment: "right", margin: [44, 12, 44, 0], fontSize: 9 }),
        defaultStyle: { fontSize: 10, color: "#13283b", lineHeight: 1.15 },
        styles: {
          title: { fontSize: 22, bold: true, margin: [0, 0, 0, 13] },
          heading: { fontSize: 14, bold: true, color: "#056b66", margin: [0, 10, 0, 4] },
          body: { margin: [0, 0, 0, 4] },
          citation: { fontSize: 9, color: "#056b66", margin: [0, 0, 0, 5] },
        },
      }, undefined, undefined, fonts);
      const blob = await new Promise<Blob>((resolve, reject) => {
        const timeout = window.setTimeout(() => reject(new Error("PDF generation exceeded the time limit.")), 45_000);
        document.getBlob((value) => { clearTimeout(timeout); resolve(value); });
      });
      if (blob.size < 100 || !(await blob.slice(0, 5).text()).startsWith("%PDF-")) throw new Error("Invalid PDF output.");
      download(blob, "nexustrace-investigation.pdf");
    } catch (error) {
      setError(error instanceof Error ? error.message : "Could not export the case report PDF.");
    } finally {
      setPdfBusy(false);
    }
  }

  return <div className="report-exports">
    <button type="button" className="button button-secondary button-small" disabled={pdfBusy} onClick={() => void exportPdf()}>
      <Download size={15} aria-hidden="true" />{pdfBusy ? "Generating PDF…" : "Export PDF"}
    </button>
    <button type="button" className="button button-secondary button-small" onClick={() => download(
      new Blob([markdownReport(reportSections(result))], { type: "text/markdown;charset=utf-8" }), "nexustrace-investigation.md",
    )}><Download size={15} aria-hidden="true" />Export Markdown</button>
    {error && <Alert>{error}</Alert>}
  </div>;
}
