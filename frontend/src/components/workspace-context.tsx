"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { HISTORY_LIMIT } from "@/lib/config";
import type { CitationRef, Health, Mode, ProviderName, Providers, Stats, Turn } from "@/lib/contracts";

interface Service {
  loading: boolean;
  health?: Health;
  stats?: Stats;
  providers?: Providers;
  healthError?: string;
  statsError?: string;
}

export type EvidenceSelection = CitationRef & { revision?: string };

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "The local request failed.";
}

function useWorkspaceState() {
  const [service, setService] = useState<Service>({ loading: true });
  const [turns, setTurns] = useState<Turn[]>([]);
  const [threadId, setThreadId] = useState<string>();
  const [focusedTurn, setFocusedTurn] = useState<string>();
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState<Mode>("deep");
  const [provider, setProvider] = useState<ProviderName>("local");
  const [context, setContext] = useState<string>();
  const [evidence, setEvidence] = useState<EvidenceSelection>();
  const active = useRef<{ id: string; controller: AbortController } | null>(null);
  const serviceRequest = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    serviceRequest.current?.abort();
    const controller = new AbortController();
    serviceRequest.current = controller;
    setService((state) => ({ ...state, loading: true }));
    const [health, stats, providers] = await Promise.allSettled([
      api.health(controller.signal), api.stats(controller.signal), api.providers(controller.signal),
    ]);
    if (controller.signal.aborted) return;
    const state: Service = {
      loading: false,
      ...(health.status === "fulfilled" ? { health: health.value } : { healthError: errorText(health.reason) }),
      ...(stats.status === "fulfilled" ? { stats: stats.value } : { statsError: errorText(stats.reason) }),
      ...(providers.status === "fulfilled" ? { providers: providers.value } : {}),
    };
    if (state.health && state.stats && state.health.dataset_revision !== state.stats.dataset_revision) {
      state.stats = undefined;
      state.statsError = "The active snapshot changed while loading statistics. Refresh to reconcile the revision.";
    }
    setService(state);
  }, []);

  useEffect(() => {
    // Defer the initial request so a development-mode remount can cancel it first.
    const startup = window.setTimeout(() => void refresh(), 0);
    return () => {
      window.clearTimeout(startup);
      serviceRequest.current?.abort();
      active.current?.controller.abort();
    };
  }, [refresh]);

  function draft(value = "", selectedMode?: Mode, anchor?: string) {
    setQuestion(value);
    setContext(anchor);
    if (selectedMode) setMode(selectedMode);
  }

  function startNew(value = "", selectedMode: Mode = "deep") {
    setThreadId(undefined);
    setFocusedTurn(undefined);
    draft(value, selectedMode);
  }

  function openTurn(turn: Turn) {
    setThreadId(turn.threadId);
    setFocusedTurn(turn.id);
    draft("", turn.mode);
  }

  function update(id: string, patch: Partial<Turn>) {
    setTurns((list) => list.map((turn) => turn.id === id ? { ...turn, ...patch } : turn));
  }

  function cancel() {
    const request = active.current;
    if (!request) return;
    active.current = null;
    request.controller.abort();
    update(request.id, { state: "canceled" });
  }

  async function submit() {
    if (active.current || !question.trim()) return;
    const id = crypto.randomUUID();
    const thread = threadId ?? id;
    const controller = new AbortController();
    active.current = { id, controller };
    const text = question.trim();
    const query = context && !text.includes(context) ? `${text}\nReference record: ${context}` : text;
    setThreadId(thread);
    setFocusedTurn(id);
    setTurns((list) => [...list, { id, threadId: thread, mode, question: text, context,
      created: Date.now(), state: "pending" as const }].slice(-HISTORY_LIMIT));
    draft();
    try {
      const result = await api.investigate(query, mode, provider, controller.signal);
      if (!controller.signal.aborted) update(id, { state: "complete", result });
    } catch (error) {
      if (!controller.signal.aborted) update(id, { state: "failed", error: errorText(error) });
    } finally {
      if (active.current?.id === id) active.current = null;
    }
  }

  return {
    service, refresh, evidence, setEvidence, turns, threadId, focusedTurn,
    question, setQuestion, mode, setMode, provider, setProvider, context, setContext, draft, startNew, openTurn,
    submit, cancel, pending: turns.some((turn) => turn.state === "pending"),
  };
}

const WorkspaceContext = createContext<ReturnType<typeof useWorkspaceState> | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const workspace = useWorkspaceState();
  return <WorkspaceContext.Provider value={workspace}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  const workspace = useContext(WorkspaceContext);
  if (!workspace) throw new Error("WorkspaceProvider is required.");
  return workspace;
}
