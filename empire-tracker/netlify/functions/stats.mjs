import { CORS_HEADERS, getTrafficStore } from "./_lib.mjs";

function jsonResp(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      ...CORS_HEADERS,
      "Content-Type": "application/json",
      "Cache-Control": "no-store",
    },
  });
}

function sanitizeDoc(doc) {
  if (!doc || typeof doc !== "object") return doc;
  const { day_hashes, ...rest } = doc;
  return rest;
}

function topSortedMap(counts, limit = 20) {
  return Object.fromEntries(
    Object.entries(counts || {})
      .sort((a, b) => b[1] - a[1])
      .slice(0, limit)
  );
}

export default async (req) => {
  if (req.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: CORS_HEADERS });
  }

  const expectedKey = (Netlify.env.get("STATS_KEY") || "").trim();
  const url = new URL(req.url);
  const providedKey = (url.searchParams.get("key") || req.headers.get("x-stats-key") || "").trim();

  if (!expectedKey || providedKey !== expectedKey) {
    return jsonResp({ error: "Unauthorized" }, 401);
  }

  const store = getTrafficStore();
  const slugParam = (url.searchParams.get("slug") || "").trim().toLowerCase();

  if (req.method === "DELETE") {
    if (!slugParam) return jsonResp({ error: "Missing slug" }, 400);
    await store.delete(`site/${slugParam}`);
    return jsonResp({ ok: true, deleted: slugParam });
  }

  if (req.method !== "GET") {
    return jsonResp({ error: "Method Not Allowed" }, 405);
  }

  if (slugParam) {
    const doc = await store.get(`site/${slugParam}`, { type: "json" });
    if (!doc) return jsonResp({ error: "Not found", slug: slugParam }, 404);
    return jsonResp(sanitizeDoc(doc));
  }

  const listed = await store.list({ prefix: "site/" });
  const blobs = listed?.blobs || [];
  const docs = [];

  for (let i = 0; i < blobs.length; i += 50) {
    const batch = blobs.slice(i, i + 50);
    const loaded = await Promise.all(
      batch.map((b) => store.get(b.key, { type: "json" }).catch(() => null))
    );
    for (const d of loaded) {
      if (d && d.slug) docs.push(sanitizeDoc(d));
    }
  }

  const todayKey = new Date().toISOString().slice(0, 10);
  const totals = {
    active_sites_count: docs.length,
    total_views: 0,
    human_views: 0,
    unique_visitors: 0,
    search_bot_views: 0,
    ai_bot_views: 0,
    other_bot_views: 0,
    clicks: 0,
    ai_referrals: 0,
    today_views: 0,
    today_humans: 0,
    today_uniques: 0,
    today_clicks: 0,
  };

  const refTotals = {};
  const countryTotals = {};

  for (const d of docs) {
    totals.total_views += d.total_views || 0;
    totals.human_views += d.human_views || 0;
    totals.unique_visitors += d.unique_visitors || 0;
    totals.search_bot_views += d.search_bot_views || 0;
    totals.ai_bot_views += d.ai_bot_views || 0;
    totals.other_bot_views += d.other_bot_views || 0;
    totals.clicks += d.clicks || 0;
    totals.ai_referrals += d.ai_referrals || 0;
    const td = d.days?.[todayKey];
    if (td) {
      totals.today_views += td.views || 0;
      totals.today_humans += td.humans || 0;
      totals.today_uniques += td.uniques || 0;
      totals.today_clicks += td.clicks || 0;
    }
    for (const [k, v] of Object.entries(d.referrers || {})) {
      refTotals[k] = (refTotals[k] || 0) + (v || 0);
    }
    for (const [k, v] of Object.entries(d.countries || {})) {
      countryTotals[k] = (countryTotals[k] || 0) + (v || 0);
    }
  }

  docs.sort((a, b) => (b.human_views - a.human_views) || (b.total_views - a.total_views));

  return jsonResp({
    generated_at: new Date().toISOString(),
    today: todayKey,
    totals,
    network_referrers: topSortedMap(refTotals, 20),
    network_countries: topSortedMap(countryTotals, 20),
    sites: docs,
  });
};
