import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import type { InvestigationResult, Neighborhood } from "../src/lib/contracts";

test("calculated chargeback report, timeline, and both download formats", async ({ page }, info) => {
  await page.goto("/investigate");
  await page.getByRole("radio", { name: /Case Report/ }).check();
  await page.getByRole("textbox", { name: "Investigation question" }).fill("What was the total financial exposure from failed chargeback reversals?");
  const response = page.waitForResponse("**/api/local/investigations");
  await page.getByRole("button", { name: "Run investigation" }).click();
  const result: InvestigationResult = await (await response).json();
  expect(result.status).toBe("partial");
  expect(result.aggregate).toMatchObject({ total_paise: 50_150_000, transaction_count: 7, event_count: 7,
    ledger_transaction_count: 43, ledger_total_paise: 60_228_800, ledger_only_count: 36 });
  await expect(page.locator(".primary-answer")).toHaveText(/INR 501,500\.00 across 7 distinct transactions/);
  await page.getByText("Verified principal by transaction", { exact: true }).click();
  await expect(page.getByRole("meter")).toHaveCount(7);
  await page.getByText(/Incident timeline \(/).click();
  await page.getByLabel("Event category").selectOption("CHARGEBACK_REVERSAL");
  await page.getByLabel("Through UTC date").fill("2026-10-10");
  await expect(page.getByText("2 dated events", { exact: true })).toBeVisible();
  const timeline = page.locator(".timeline");
  await timeline.getByText("2026-10-04T09:12:10Z", { exact: true }).click();
  await timeline.getByRole("button", { name: "[LOG: payment_gateway.csv:635]", exact: true }).click();
  await expect(page.getByRole("dialog").getByText("Original verified", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");

  for (const [format, extension] of [["Markdown", "md"], ["PDF", "pdf"]] as const) {
    const download = page.waitForEvent("download", { timeout: 50_000 });
    await page.getByRole("button", { name: `Export ${format}`, exact: true }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe(`nexustrace-investigation.${extension}`);
    const destination = info.outputPath(`chargeback.${extension}`);
    await file.saveAs(destination);
    const contents = await readFile(destination);
    if (extension === "pdf") {
      expect(contents.subarray(0, 5).toString()).toBe("%PDF-");
      expect(contents.subarray(-32).toString()).toContain("%%EOF");
    } else {
      for (const expected of ["Executive summary", "INR 501,500.00", "INR 602,288.00", "[LOG: payment_gateway.csv:635]", "[SQL: transactions:TXN-00159]",
        "Evidence register"]) expect(contents.toString()).toContain(expected);
      expect(contents.toString()).toContain("realized loss are unresolved");
    }
  }
});

test("relationship graph filters and expands only nodes from the original graph", async ({ page }) => {
  await page.goto("/graph");
  await page.getByRole("searchbox", { name: "Entity name or identifier" }).fill("PAY-8801");
  const pending = page.waitForResponse("**/api/local/graph/neighborhood");
  await page.getByRole("button", { name: "Find entity" }).click();
  const graph: Neighborhood = await (await pending).json();
  expect(graph.seed).toBe("PAY-8801");
  const approver = graph.edges.find((edge) => edge.predicate === "approved_by");
  expect(approver).toMatchObject({ object: "EMP-040", source_type: "sql", citation: "[SQL: payouts:PAY-8801]" });
  await page.getByLabel("Relationship type").selectOption("approved_by");
  const panel = page.getByRole("region", { name: "Selected entity and relationship evidence" });
  const approval = panel.getByRole("listitem").filter({ hasText: /approved by/ });
  await expect(approval).toBeVisible();
  await expect(panel.getByRole("listitem")).toHaveCount(1);
  await approval.getByRole("button", { name: approver!.citation, exact: true }).click();
  await expect(page.getByRole("dialog").getByText("Original verified", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByLabel("Selected entity", { exact: true }).selectOption("EMP-040");
  const expanded = page.waitForResponse("**/api/local/graph/neighborhood");
  await page.getByRole("button", { name: "Expand this entity", exact: true }).click();
  expect((await (await expanded).json()).seed).toBe("EMP-040");
});

test("analytics presents SQL and log results with row-level source citations", async ({ page, request }) => {
  await page.goto("/analytics");
  await page.getByLabel("Verified relation").selectOption("transactions");
  const query = page.getByRole("textbox", { name: "Read-only SQL" });
  const params = page.getByRole("textbox", { name: "Positional parameters" });
  await query.fill("SELECT txn_id, amount_inr FROM transactions WHERE status=? ORDER BY txn_id");
  await params.fill('["FAILED_REVERSAL"]');
  await page.getByRole("button", { name: "Run query" }).click();
  await expect(page.getByText("43 of 43 returned rows")).toBeVisible();
  await page.getByLabel("Filter returned rows").fill("TXN-00159");
  await expect(page.getByText("1 of 43 returned rows")).toBeVisible();
  await expect(page.getByRole("button", { name: "[SQL: transactions:TXN-00159]", exact: true })).toBeVisible();
  await page.getByLabel("Source family").selectOption("log");
  await page.getByLabel("Verified relation").selectOption("log_payment_gateway");
  await query.fill("SELECT event_type, txn_id, amount_inr FROM log_payment_gateway WHERE line_number=?");
  await params.fill("[635]");
  await page.getByRole("button", { name: "Run query" }).click();
  await page.getByRole("button", { name: "[LOG: payment_gateway.csv:635]", exact: true }).click();
  await expect(page.getByRole("dialog").getByText("Original verified", { exact: true })).toBeVisible();
  expect((await request.post("/api/local/analytics/query", { data: { sql: "SELECT * FROM evidence" } })).status()).toBe(422);
});
