import { CORS_HEADERS, recordEvent } from "./_lib.mjs";

export default async (req, context) => {
  if (req.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: CORS_HEADERS });
  }
  if (req.method !== "POST") {
    return new Response("Method Not Allowed", { status: 405, headers: CORS_HEADERS });
  }

  let payload = {};
  try {
    const raw = await req.text();
    if (raw) payload = JSON.parse(raw);
  } catch {
    return new Response("Invalid JSON", { status: 400, headers: CORS_HEADERS });
  }

  const ua = req.headers.get("user-agent") || "";
  const country = context?.geo?.country?.code || "UNK";
  const clientIp =
    req.headers.get("x-nf-client-connection-ip") ||
    (req.headers.get("x-forwarded-for") || "").split(",")[0].trim() ||
    "";

  const res = await recordEvent({
    slug: payload.s || payload.slug || "",
    host: payload.h || payload.host || "",
    path: payload.p || payload.path || "/",
    eventType: payload.e || payload.event || "view",
    referrer: payload.r || payload.ref || "",
    utmSource: payload.u || payload.utm || "",
    targetUrl: payload.t || payload.target || "",
    userAgent: ua,
    country,
    clientIp,
  });

  if (!res.ok) {
    return new Response(JSON.stringify(res), {
      status: 400,
      headers: { ...CORS_HEADERS, "Content-Type": "application/json" },
    });
  }

  return new Response(null, { status: 204, headers: CORS_HEADERS });
};
