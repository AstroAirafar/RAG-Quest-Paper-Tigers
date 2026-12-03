"use client";

import { FileText, Layers3, LoaderCircle, PanelTop, Send, Square, X, Zap } from "lucide-react";
import { useEffect, useRef } from "react";
import { MODES, PROVIDER_LABELS, QUERY_LIMIT, SUGGESTIONS } from "@/lib/config";
import type { Mode, ProviderName } from "@/lib/contracts";
import { followUp } from "@/lib/presentation";
import { InvestigationResultView } from "./investigation-result";
import { Alert, PageHeading } from "./ui";
import { useWorkspace } from "./workspace-context";

const modeIcons = { quick: Zap, deep: Layers3, case_report: FileText };

export function Investigation() {
  const workspace = useWorkspace();
  const { turns, threadId, focusedTurn, question, mode, provider, setProvider, service, context, pending, setQuestion, setMode, setContext, draft, submit, cancel } = workspace;
  const input = useRef<HTMLTextAreaElement>(null);
  const thread = turns.filter((turn) => turn.threadId === threadId);
  const text = question.trim();
  const length = text.length + (context && !text.includes(context) ? `\nReference record: ${context}`.length : 0);

  useEffect(() => {
    if (focusedTurn) document.getElementById(`turn-${focusedTurn}`)?.scrollIntoView({ block: "start" });
  }, [focusedTurn]);

  function fill(value: string, selectedMode: Mode, anchor?: string) {
    draft(value, selectedMode, anchor);
    input.current?.focus();
  }

  return <>
    <PageHeading title="Investigate" description="Ask a question, review the findings and open the evidence behind each claim." />
    <div className="investigation-layout">
      <div className="investigation-main">
        <form className="panel composer" onSubmit={(event) => { event.preventDefault(); if (length <= QUERY_LIMIT) void submit(); }}>
          <fieldset className="mode-fieldset"><legend>Investigation mode</legend>
            <div className="mode-grid">{Object.entries(MODES).map(([id, option]) => {
              const Icon = modeIcons[id as Mode];
              return <label key={id} className="mode-option"><input type="radio" name="mode" value={id} checked={mode === id}
                onChange={() => setMode(id as Mode)} /><span className="mode-content"><Icon size={17} aria-hidden="true" />
                  <span><strong>{option.label}</strong><small>{option.description}</small></span></span></label>;
            })}</div>
          </fieldset>
          {service.providers?.hosted_enabled && <div className="provider-select"><label htmlFor="investigation-provider">Answer provider</label>
            <select id="investigation-provider" value={provider} onChange={(event) => setProvider(event.target.value as ProviderName)}>
              {service.providers.options.map((option) => <option value={option.name} key={option.name} disabled={!option.available}>
                {PROVIDER_LABELS[option.name]}{option.model ? ` · ${option.model}` : ""}{option.available ? "" : " · Unavailable"}
              </option>)}
            </select>
            {provider !== "local" && <p className="panel-note">This provider receives bounded cited evidence. The local engine handles fallback.</p>}
          </div>}
          <label className="question-label" htmlFor="question">{thread.length ? "Follow-up question" : "Investigation question"}</label>
          {context && <div className="context-chip">Context record <strong>{context}</strong><button type="button" className="icon-button"
            aria-label="Remove reference context" onClick={() => setContext(undefined)}><X size={15} aria-hidden="true" /></button></div>}
          <textarea id="question" ref={input} placeholder="What would you like to investigate?" rows={4} required maxLength={QUERY_LIMIT}
            aria-describedby="question-count" value={question} onChange={(event) => setQuestion(event.target.value)} />
          <div className="composer-actions"><span id="question-count" className={length > QUERY_LIMIT ? "length-error" : "muted"}>{length.toLocaleString()} / {QUERY_LIMIT.toLocaleString()} characters</span>
            {pending ? <button className="button button-secondary" type="button" onClick={cancel}><Square size={15} aria-hidden="true" /> Cancel request</button>
              : <button className="button button-primary" type="submit" disabled={!text || length > QUERY_LIMIT}><Send size={16} aria-hidden="true" /> Run investigation</button>}
          </div>
        </form>

        <section className="thread" aria-label="Investigation conversation">
          {thread.map((turn) => {
            const suggestion = turn.result && followUp(turn.result);
            return <article className="panel turn" id={`turn-${turn.id}`} key={turn.id} aria-busy={turn.state === "pending"}>
              <header className="turn-heading"><span className="turn-mode">{MODES[turn.mode].label}</span>
                <h2>{turn.question}</h2>{turn.context && <p>Reference record · {turn.context}</p>}</header>
              {turn.state === "pending" && <div className="processing" role="status"><LoaderCircle size={21} className="spinner" aria-hidden="true" />
                <div><strong>Processing investigation</strong><p>Findings and tool activity appear when the request completes.</p></div>
              </div>}
              {turn.state === "canceled" && <div className="turn-feedback"><p role="status">Request canceled in this workspace. The bounded backend run may finish in the background.</p>
                <button type="button" className="text-button" onClick={() => fill(turn.question, turn.mode, turn.context)}>Restore question</button></div>}
              {turn.state === "failed" && <div className="turn-feedback"><Alert>{turn.error}</Alert>
                <button type="button" className="text-button" onClick={() => fill(turn.question, turn.mode, turn.context)}>Restore question</button></div>}
              {turn.result && <InvestigationResultView result={turn.result} />}
              {suggestion && <div className="follow-up"><button className="button button-secondary button-small" type="button"
                onClick={() => fill(suggestion.question, "quick", suggestion.anchor)}>Ask about {suggestion.anchor}</button></div>}
            </article>;
          })}
        </section>
      </div>
      <aside className="panel workspace-side" aria-labelledby="workspace-help">
        <div className="section-heading"><div><h2 id="workspace-help"><PanelTop size={18} aria-hidden="true" /> Suggested questions</h2></div></div>
        <ul className="suggestion-list">{SUGGESTIONS.map((item) => <li key={item.topic}>
          <button type="button" onClick={() => fill(item.question, item.mode)}><span className="suggestion-topic">{item.topic}</span><span>{item.question}</span></button>
        </li>)}</ul>
      </aside>
    </div>
  </>;
}
