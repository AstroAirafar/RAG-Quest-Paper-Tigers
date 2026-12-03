import { proxy } from "@/lib/server-proxy";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type Context = RouteContext<"/api/local/[...route]">;

export async function GET(request: Request, context: Context) {
  return proxy(request, (await context.params).route);
}

export async function POST(request: Request, context: Context) {
  return proxy(request, (await context.params).route);
}
