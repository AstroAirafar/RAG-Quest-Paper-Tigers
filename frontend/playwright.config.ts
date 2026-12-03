import path from "node:path";
import { defineConfig } from "@playwright/test";

const windows = process.platform === "win32";
const root = path.resolve(__dirname, "..");
const python = windows ? ".\\.venv\\Scripts\\python.exe" : ".venv/bin/python";
const npm = windows ? "npm.cmd" : "npm";
const api = "http://127.0.0.1:8011";
const frontend = "http://127.0.0.1:3011";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 240_000,
  expect: { timeout: 15_000 },
  use: { baseURL: frontend, ...(windows ? { channel: "msedge" } : {}), trace: "off", actionTimeout: 15_000 },
  webServer: [
    {
      cwd: root,
      command: `${python} -m backend.nexustrace serve --host 127.0.0.1 --port 8011`,
      url: `${api}/health`,
      env: { NEXUSTRACE_PROVIDER: "local" },
      timeout: 60_000,
    },
    {
      cwd: __dirname,
      command: `${npm} run start -- --port 3011`,
      url: frontend,
      env: { NEXUSTRACE_BACKEND_URL: api, NEXT_TELEMETRY_DISABLED: "1" },
      timeout: 60_000,
    },
  ],
});
