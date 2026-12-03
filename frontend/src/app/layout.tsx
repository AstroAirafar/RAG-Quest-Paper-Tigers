import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AppShell } from "@/components/app-shell";
import { WorkspaceProvider } from "@/components/workspace-context";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "NexusTrace", template: "%s | NexusTrace" },
  description: "Local evidence and investigation workspace by Team Paper Tigers.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body><WorkspaceProvider><AppShell>{children}</AppShell></WorkspaceProvider></body></html>;
}
