/**
 * Runtime API proxy: forwards /api/* to the DAFTAR backend.
 *
 * Why a route handler instead of next.config rewrites: rewrite destinations are
 * fixed when `next build` runs, but the backend origin differs between local
 * dev (http://localhost:8000), docker-compose (http://backend:8000) and hosted
 * deployments. This handler reads DAFTAR_BACKEND_URL per request.
 */

import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

function backendOrigin(): string {
  return (process.env.DAFTAR_BACKEND_URL || "http://localhost:8000").replace(/\/+$/, "");
}

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const target = `${backendOrigin()}/api/${path.join("/")}${req.nextUrl.search}`;

  const headers = new Headers();
  const contentType = req.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  const accept = req.headers.get("accept");
  if (accept) headers.set("accept", accept);

  const hasBody = !["GET", "HEAD"].includes(req.method);
  const body = hasBody ? await req.arrayBuffer() : undefined;
  if (body && body.byteLength === 0) {
    // send no body for empty POSTs
  }

  try {
    const upstream = await fetch(target, {
      method: req.method,
      headers,
      body: body && body.byteLength > 0 ? body : undefined,
      cache: "no-store",
      redirect: "manual",
    });

    const outHeaders = new Headers();
    upstream.headers.forEach((value, key) => {
      // Hop-by-hop headers are not forwarded.
      if (["content-encoding", "content-length", "transfer-encoding", "connection"].includes(key.toLowerCase())) return;
      outHeaders.set(key, value);
    });

    return new Response(upstream.body, { status: upstream.status, headers: outHeaders });
  } catch {
    return Response.json(
      { detail: `Cannot reach the DAFTAR backend at ${backendOrigin()}. Is the API server running?` },
      { status: 502 }
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;
export const HEAD = proxy;
