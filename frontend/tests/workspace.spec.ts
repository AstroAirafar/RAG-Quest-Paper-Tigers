import { readFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";
import type { EvidenceDetail, InvestigationResult, Stats } from "../src/lib/contracts";

type Question = { split: string; question: string; gold: string[] };
const official = (JSON.parse(readFileSync(path.resolve(__dirname, "../../evaluation/questions.json"), "utf8")) as Question[])
  .filter((item) => item.split === "official");

async function openOriginal(page: Page, citation: Locator, expected: string, revision: string) {
  const response = page.waitForResponse((item) => /\/api\/local\/evidence\/ev_[a-f0-9]+$/.test(item.url()));
  await citation.click();
  const result = await response;
  expect(result.ok()).toBeTruthy();
  const detail = (await result.json()) as EvidenceDetail;
  expect(detail.citation).toBe(expected);
  expect(detail.dataset_revision).toBe(revision);
  expect(detail.original_verified).toBe(true);
  expect(detail.source_sha256).toMatch(/^[0-9a-f]{64}$/);
  const drawer = page.getByRole("dialog", { name: "Evidence inspection" });
  await expect(drawer.getByText("Original verified", { exact: true })).toBeVisible();
  await expect(drawer.getByRole("heading", { name: "Original excerpt", exact: true })).toBeVisible();
  await expect(drawer.locator("pre")).not.toBeEmpty();
  return { drawer, detail };
}

test("dashboard presents the active snapshot and works at a phone viewport", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const pendingStats = page.waitForResponse("**/api/local/stats");
  await page.goto("/");
  const response = await pendingStats;
  expect(response.ok()).toBeTruthy();
  const stats = (await response.json()) as Stats;
  expect(stats.sources.reduce((total, source) => total + source.records, 0)).toBe(stats.indexed_records);
  await expect(page.getByRole("heading", { name: "Investigation overview" })).toBeVisible();
  const snapshot = page.getByRole("region", { name: "Snapshot statistics" });
  await expect(snapshot.getByText(stats.indexed_records.toLocaleString("en-US"), { exact: true })).toBeVisible();
  await expect(snapshot.getByText(stats.source_files.toLocaleString("en-US"), { exact: true })).toBeVisible();
  await expect(page.getByText(stats.dataset_revision.slice(0, 12), { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("link", { name: "View service status" }).click();
  await expect(page.getByRole("heading", { name: "Settings & service status" })).toBeVisible();
  await expect(page.getByText(stats.dataset_revision, { exact: true })).toBeVisible();
  await expect(page.getByText("Local engine", { exact: true })).toBeVisible();
});

for (const [index, item] of official.entries()) {
  const mode = index === 0 ? "deep" : "case_report";
  test(`official sample ${index + 1} completes with original claim citations in ${mode}`, async ({ page }) => {
    await page.goto("/investigate");
    await page.getByRole("radio", { name: mode === "deep" ? /Deep Investigation/ : /Case Report/ }).check();
    await page.getByRole("textbox", { name: "Investigation question" }).fill(item.question);
    const response = page.waitForResponse("**/api/local/investigations", { timeout: 160_000 });
    await page.getByRole("button", { name: "Run investigation" }).click();
    await expect(page.getByText("Processing on the local engine")).toBeVisible();
    const answer = await response;
    expect(answer.ok()).toBeTruthy();
    const result = (await answer.json()) as InvestigationResult;
    expect(result.mode).toBe(mode);
    expect(result.status).toBe("answered");
    expect(result.unresolved).toEqual([]);
    expect(result.component_coverage?.length).toBeGreaterThan(0);
    expect(result.component_coverage?.every((part) => part.claim_supported)).toBe(true);
    const revision = result.dataset_revision as string;
    expect(revision).toMatch(/^[0-9a-f]{40}$/);
    const findings = page.locator(".claim-list");
    const expectedFindings = index === 0
      ? [/AetherStream/i, /420,?000/, /Priya Sharma/i]
      : [/mwi-staging-webrtc-sdk-01/i, /webrtc_sdk_v3_internal\.tar\.gz/i, /payout_ledger_q3_2026\.csv/i, /4\.2/];
    for (const finding of expectedFindings) await expect(findings).toContainText(finding);
    if (mode === "case_report") {
      await expect(page.getByRole("heading", { name: "Case report", exact: true })).toBeVisible();
      await page.getByText("Policy comparisons", { exact: true }).click();
      await expect(page.getByText("Requires human review", { exact: true }).first()).toBeVisible();
    }

    const claimIds = new Map((result.evidence ?? []).map((source) => [source.evidence_id, source.citation]));
    const links = (result.claims ?? []).flatMap((claim) => claim.evidence_ids.map((id, i) => [id, claim.citations[i]]));
    expect(links.every(([id, citation]) => claimIds.get(id) === citation)).toBe(true);
    for (const citation of item.gold) {
      const link = findings.getByRole("button", { name: citation, exact: true }).first();
      const { drawer, detail } = await openOriginal(page, link, citation, revision);
      expect(links).toContainEqual([detail.evidence_id, citation]);
      if (citation.startsWith("[DOC:")) await expect(drawer.getByText("page", { exact: true })).toBeVisible();
      if (citation.startsWith("[SQL:")) await expect(drawer.getByRole("heading", { name: "Recorded fields" })).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(drawer).toBeHidden();
      await expect(link).toBeFocused();
    }
    console.log(`Official ${index + 1} ${mode}: ${result.component_coverage?.length} supported components, ${links.length} resolved claim links, ${item.gold.length} original citations opened, ${result.elapsed_seconds}s backend.`);
  });
}

test("quick answer, clipboard, reference follow-up and history use the real workspace", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/investigate");
  await page.getByRole("button", { name: /Who leads project PRJ-05/ }).click();
  await expect(page.getByRole("radio", { name: /Quick Answer/ })).toBeChecked();
  await page.getByRole("button", { name: "Run investigation" }).click();
  await expect(page.getByRole("button", { name: "[SQL: projects:PRJ-05]", exact: true }).first()).toBeVisible({ timeout: 150_000 });
  await page.getByRole("button", { name: "Copy answer" }).click();
  await expect(page.getByRole("button", { name: "Copied", exact: true })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("[SQL: projects:PRJ-05]");
  await page.getByRole("button", { name: "Ask about PRJ-05" }).click();
  const followUp = page.getByRole("textbox", { name: "Follow-up question" });
  await expect(followUp).toHaveValue(/PRJ-05/);
  await followUp.fill("What does this original record document?");
  const sent = page.waitForRequest("**/api/local/ask");
  await page.getByRole("button", { name: "Run investigation" }).click();
  expect((await sent).postDataJSON().question).toContain("Reference record: PRJ-05");
  await expect(page.getByRole("heading", { name: "Findings" })).toHaveCount(2, { timeout: 150_000 });
  await page.getByRole("link", { name: "History", exact: true }).click();
  await page.getByRole("link", { name: /Who leads project PRJ-05/ }).click();
  await expect(page.getByRole("heading", { name: "Who leads project PRJ-05?" })).toBeVisible();
});

test("evidence search applies the source filter and opens an original log record", async ({ page, request }) => {
  const stats = (await (await request.get("/api/local/stats")).json()) as Stats;
  await page.goto("/evidence");
  await page.getByRole("searchbox", { name: "Evidence query" }).fill("PGW-0000005");
  await page.getByLabel("Source type").selectOption("log");
  const pending = page.waitForResponse("**/api/local/evidence/search");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  const response = await pending;
  expect(response.ok()).toBeTruthy();
  const { hits } = await response.json();
  expect(hits.length).toBeGreaterThan(0);
  expect(hits.every((hit: { source_type: string }) => hit.source_type === "log")).toBe(true);
  const citation = "[LOG: payment_gateway.csv:15]";
  const { drawer, detail } = await openOriginal(page, page.getByRole("button", { name: citation, exact: true }), citation, stats.dataset_revision);
  expect(detail.source_type).toBe("log");
  expect(detail.excerpt).toContain("PGW-0000005");
  await expect(drawer.getByRole("heading", { name: "Recorded fields" })).toBeVisible();
  await drawer.getByRole("button", { name: "Close evidence inspection" }).click();
  await page.route("**/api/local/evidence/ev_*", (route) => route.fulfill({ status: 404, json: { detail: "Evidence ID not found." } }));
  await page.getByRole("button", { name: citation, exact: true }).click();
  await expect(drawer.getByRole("alert")).toHaveText(/Evidence ID not found/);
});

test("browser can stop waiting on an investigation", async ({ page }) => {
  let finish!: () => void;
  const held = new Promise<void>((resolve) => { finish = resolve; });
  await page.route("**/api/local/investigations", async (route) => {
    await held;
    await route.abort().catch(() => {});
  });
  try {
    await page.goto("/investigate");
    await page.getByRole("textbox", { name: "Investigation question" }).fill("Find source context for this request.");
    const sent = page.waitForRequest("**/api/local/investigations");
    await page.getByRole("button", { name: "Run investigation" }).click();
    await sent;
    await page.getByRole("button", { name: "Cancel request" }).click();
    await expect(page.getByText(/Request canceled in this workspace/)).toBeVisible();
    await page.getByRole("button", { name: "Restore question" }).click();
    await expect(page.getByRole("textbox", { name: "Follow-up question" })).toHaveValue("Find source context for this request.");
  } finally {
    finish();
  }
});

test("same-origin relay enforces allowed endpoints, provider and body size", async ({ request }) => {
  const ask = "/api/local/ask";
  expect((await request.get("/api/local/openapi.json")).status()).toBe(404);
  expect((await request.get("/api/local/health", { headers: { Host: "external.example" } })).status()).toBe(400);
  expect((await request.post(ask, { headers: { Origin: "https://external.example" }, data: { question: "test" } })).status()).toBe(403);
  expect((await request.post(ask, { data: { question: "test", provider: "openai" } })).status()).toBe(422);
  expect((await request.post(ask, { data: { question: "x".repeat(70_000) } })).status()).toBe(413);
  expect((await request.get(`/api/local/evidence/ev_${"0".repeat(64)}`)).status()).toBe(404);
});
