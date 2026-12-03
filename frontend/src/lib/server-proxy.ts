import { EVIDENCE_ID, REQUEST_BODY_LIMIT, RESPONSE_TIMEOUT_MS } from "./config";

const loopbackHost = /^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?$/i;
const noStore = { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" };

class RequestError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

function backendOrigin() {
  const value = new URL(process.env.NEXUSTRACE_BACKEND_URL || "http://127.0.0.1:8000");
  if (value.protocol !== "http:" || !["127.0.0.1", "[::1]"].includes(value.hostname) ||
      value.username || value.password || value.pathname !== "/" || value.search || value.hash) {
    throw new Error("Invalid loopback API configuration");
  }
  return value.origin;
}

function upstreamPath(method: string, route: string[]) {
  if (method === "GET") {
    if (route.length === 1 && route[0] === "health") return "/health";
    if (route.length === 1 && route[0] === "stats") return "/api/stats";
    if (route.length === 1 && route[0] === "providers") return "/api/providers";
    if (route.length === 2 && route[0] === "analytics" && route[1] === "schema") return "/api/analytics/schema";
    if (route.length === 2 && route[0] === "evidence" && EVIDENCE_ID.test(route[1])) {
      return `/api/evidence/${route[1]}?include_fields=true`;
    }
  }
  if (method === "POST") {
    if (route.length === 1 && route[0] === "ask") return "/api/ask";
    if (route.length === 1 && route[0] === "investigations") return "/api/investigations";
    if (route.length === 2 && route[0] === "evidence" && route[1] === "search") return "/api/evidence/search";
    if (route.length === 2 && route[0] === "analytics" && route[1] === "query") return "/api/analytics/query";
    if (route.length === 2 && route[0] === "graph" && route[1] === "neighborhood") return "/api/graph/neighborhood";
    if (route.length === 2 && route[0] === "providers" && route[1] === "check") return "/api/providers/check";
  }
  throw new RequestError(404, "Local endpoint not found.");
}

async function localBody(request: Request, path: string) {
  if (request.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase() !== "application/json") {
    throw new RequestError(415, "Send an application/json request.");
  }
  const tooLarge = new RequestError(413, "Request body exceeds 64 KiB.");
  if (Number(request.headers.get("content-length")) > REQUEST_BODY_LIMIT) throw tooLarge;
  const reader = request.body?.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let size = 0;
  let content = "";
  let payload: unknown;
  try {
    while (reader) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > REQUEST_BODY_LIMIT) {
        void reader.cancel().catch(() => {});
        throw tooLarge;
      }
      content += decoder.decode(value, { stream: true });
    }
    payload = JSON.parse(content + decoder.decode());
  } catch (error) {
    if (error instanceof RequestError) throw error;
    throw new RequestError(400, "Invalid JSON request.");
  } finally {
    reader?.releaseLock();
  }

  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new RequestError(422, "The request body must be a JSON object.");
  }
  const hostedEnabled = process.env.NEXUSTRACE_ALLOW_HOSTED === "1";
  if (path === "/api/providers/check" && !hostedEnabled) {
    throw new RequestError(422, "Hosted access is disabled for this workspace.");
  }
  if (path !== "/api/ask" && path !== "/api/investigations") return JSON.stringify(payload);
  const body = payload as { provider?: unknown };
  if (Object.keys(body).some((key) => !["question", "mode", "provider"].includes(key))) {
    throw new RequestError(422, "The workspace accepts a question, mode and configured provider.");
  }
  const provider = body.provider ?? "local";
  if (typeof provider !== "string" || !["local", "openai", "anthropic", "gemini"].includes(provider) ||
      (provider !== "local" && !hostedEnabled)) {
    throw new RequestError(422, "That provider is unavailable for this workspace.");
  }
  return JSON.stringify({ ...body, provider, offline_fallback: provider !== "local" });
}

export async function proxy(request: Request, route: string[]) {
  const fail = (status: number, detail: string) => Response.json({ detail }, { status, headers: noStore });
  const timeout = AbortSignal.timeout(RESPONSE_TIMEOUT_MS);
  try {
    const host = request.headers.get("host") || "";
    const origin = request.headers.get("origin");
    const fetchSite = request.headers.get("sec-fetch-site");
    if (!loopbackHost.test(host)) return fail(400, "A loopback Host header is required.");
    if ((origin && origin.toLowerCase() !== `http://${host.toLowerCase()}`) ||
        (fetchSite && !["same-origin", "none"].includes(fetchSite))) {
      return fail(403, "Cross-origin requests are unavailable.");
    }

    const path = upstreamPath(request.method, route);
    let backend: string;
    try {
      backend = backendOrigin();
    } catch {
      return fail(503, "Configure NEXUSTRACE_BACKEND_URL with a loopback HTTP address.");
    }
    const body = request.method === "POST" ? await localBody(request, path) : undefined;
    const upstream = await fetch(backend + path, {
      method: request.method,
      headers: { Accept: "application/json", ...(body ? { "Content-Type": "application/json" } : {}) },
      body,
      signal: AbortSignal.any([request.signal, timeout]),
      redirect: "error",
      cache: "no-store",
    });
    if (!upstream.headers.get("content-type")?.includes("application/json")) {
      return fail(502, "The local API returned an unexpected response.");
    }
    if (path === "/api/providers" && upstream.ok) {
      return Response.json({ ...await upstream.json(), hosted_enabled: process.env.NEXUSTRACE_ALLOW_HOSTED === "1" }, { headers: noStore });
    }
    return new Response(upstream.body, {
      status: upstream.status,
      headers: { ...noStore, "Content-Type": "application/json" },
    });
  } catch (error) {
    if (error instanceof RequestError) return fail(error.status, error.message);
    if (timeout.aborted) return fail(504, "The local API did not respond before the time limit.");
    return fail(503, "Could not connect to the local NexusTrace API. Check that the backend is running.");
  }
}
