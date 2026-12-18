import { recordEvent } from "./_lib.mjs";

const PIXEL_GIF = Uint8Array.from([
  71, 73, 70, 56, 57, 97, 1, 0, 1, 0, 128, 0, 0, 0, 0, 0,
  255, 255, 255, 33, 249, 4, 1, 0, 0, 0, 0, 44, 0, 0, 0, 0,
  1, 0, 1, 0, 0, 2, 2, 68, 1, 0, 59
]);

export default async (req, context) => {
  try {
    const url = new URL(req.url);
    const slug = url.searchParams.get("s") || "";
    const host = url.searchParams.get("h") || "";
    const path = url.searchParams.get("p") || "/";
    const ua = req.headers.get("user-agent") || "";
    const referrer = req.headers.get("referer") || "";
    const country = context?.geo?.country?.code || "UNK";
    const clientIp =
      req.headers.get("x-nf-client-connection-ip") ||
      (req.headers.get("x-forwarded-for") || "").split(",")[0].trim() ||
      "";

    if (slug) {
      await recordEvent({
        slug,
        host,
        path,
        eventType: "view",
        referrer,
        utmSource: "",
        targetUrl: "",
        userAgent: ua,
        country,
        clientIp,
      });
    }
  } catch {
    // Never break image rendering
  }

  return new Response(PIXEL_GIF, {
    status: 200,
    headers: {
      "Content-Type": "image/gif",
      "Cache-Control": "no-store, no-cache, must-revalidate, proxy-revalidate",
      "Access-Control-Allow-Origin": "*",
    },
  });
};
