import crypto from "node:crypto";
import { getStore } from "@netlify/blobs";

export const STORE_NAME = "empire-traffic-v1";
export const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, x-stats-key",
  "Access-Control-Max-Age": "86400",
};

const SLUG_RE = /^[a-z0-9_-]{2,120}$/;

const AI_BOT_RE = /gptbot|oai-searchbot|claudebot|claude-web|perplexitybot|google-extended|applebot-extended|ccbot|bytespider/i;
const SEARCH_BOT_RE = /googlebot|bingbot|yandex|duckduckbot|baiduspider|slurp|applebot/i;
const OTHER_BOT_RE = /bot|crawl|spider|headless|lighthouse|curl|wget|python-requests|python-urllib|axios|ahrefs|semrush|uptime|pingdom|monitor/i;

export function getTrafficStore() {
  return getStore({ name: STORE_NAME, consistency: "strong" });
}

export function normalizeReferrer(referrer, currentHost) {
  if (!referrer || typeof referrer !== "string") return "direct";
  const raw = referrer.trim();
  if (!raw) return "direct";
  try {
    const parsed = new URL(raw);
    let host = parsed.hostname.toLowerCase().replace(/^www\./, "");
    const cur = (currentHost || "").toLowerCase().replace(/^www\./, "");
    if (!host || (cur && host === cur)) return "direct";
    if (host === "google" || host.startsWith("google.") || host.includes(".google.")) return "google";
    if (host === "bing.com" || host.endsWith(".bing.com")) return "bing";
    if (host === "duckduckgo.com" || host.endsWith(".duckduckgo.com")) return "duckduckgo";
    if (host === "t.co") return "x.com";
    return host.slice(0, 80);
  } catch {
    return "direct";
  }
}

export function detectAiEngine(referrer, utmSource) {
  const ref = (referrer || "").toLowerCase();
  const utm = (utmSource || "").toLowerCase();
  if (ref.includes("chatgpt.com") || ref.includes("openai.com") || ref.includes("com.openai") || utm.includes("chatgpt")) return "ChatGPT";
  if (ref.includes("gemini.google.com") || utm.includes("gemini")) return "Google Gemini";
  if (ref.includes("perplexity.ai") || utm.includes("perplexity")) return "Perplexity";
  if (ref.includes("claude.ai") || utm.includes("claude")) return "Claude";
  if (ref.includes("copilot.microsoft.com") || ref.includes("bing.com/chat") || utm.includes("copilot")) return "Microsoft Copilot";
  if (ref.includes("deepseek.com") || utm.includes("deepseek")) return "DeepSeek";
  if (ref.includes("meta.ai") || utm.includes("meta.ai")) return "Meta AI";
  return "";
}

export function classifyTraffic(ua, ref, utm, currentHost) {
  const uaStr = (ua || "").trim();
  const ai_engine = detectAiEngine(ref, utm);
  let bot_type = "";
  if (!uaStr) {
    bot_type = "other_bot";
  } else if (AI_BOT_RE.test(uaStr)) {
    bot_type = "ai_bot";
  } else if (SEARCH_BOT_RE.test(uaStr)) {
    bot_type = "search_bot";
  } else if (OTHER_BOT_RE.test(uaStr)) {
    bot_type = "other_bot";
  }
  const ref_domain = normalizeReferrer(ref, currentHost);
  return { ai_engine, bot_type, ref_domain };
}

function capMap(obj, limit = 30) {
  const entries = Object.entries(obj || {});
  if (entries.length <= limit) return obj || {};
  entries.sort((a, b) => b[1] - a[1]);
  return Object.fromEntries(entries.slice(0, limit));
}

function pruneDays(days, keepDays = 90) {
  const keys = Object.keys(days || {}).sort();
  if (keys.length <= keepDays) return days || {};
  const kept = keys.slice(-keepDays);
  const out = {};
  for (const k of kept) out[k] = days[k];
  return out;
}

function pruneDayHashes(dayHashes, keepDays = 7) {
  const keys = Object.keys(dayHashes || {}).sort();
  if (keys.length <= keepDays) return dayHashes || {};
  const kept = keys.slice(-keepDays);
  const out = {};
  for (const k of kept) out[k] = dayHashes[k];
  return out;
}

export async function recordEvent({
  slug,
  host = "",
  path = "/",
  eventType = "view",
  referrer = "",
  utmSource = "",
  targetUrl = "",
  userAgent = "",
  country = "UNK",
  clientIp = "",
}) {
  const cleanSlug = String(slug || "").trim().toLowerCase();
  if (!SLUG_RE.test(cleanSlug)) {
    return { ok: false, reason: "invalid_slug" };
  }

  const ev = eventType === "click" ? "click" : "view";
  const cleanHost = String(host || "").trim().toLowerCase().slice(0, 120);
  const cleanPath = String(path || "/").trim().slice(0, 160) || "/";
  const cleanCountry = String(country || "UNK").trim().toUpperCase().slice(0, 8) || "UNK";
  const cleanTarget = String(targetUrl || "").trim().slice(0, 240);

  const { ai_engine, bot_type, ref_domain } = classifyTraffic(userAgent, referrer, utmSource, cleanHost);
  const nowIso = new Date().toISOString();
  const dayKey = nowIso.slice(0, 10);

  const store = getTrafficStore();
  const blobKey = `site/${cleanSlug}`;
  let doc = null;
  try {
    doc = await store.get(blobKey, { type: "json" });
  } catch {
    doc = null;
  }

  if (!doc || typeof doc !== "object") {
    doc = {
      slug: cleanSlug,
      host: cleanHost,
      total_views: 0,
      human_views: 0,
      unique_visitors: 0,
      search_bot_views: 0,
      ai_bot_views: 0,
      other_bot_views: 0,
      clicks: 0,
      ai_referrals: 0,
      first_seen: nowIso,
      last_seen: nowIso,
      days: {},
      day_hashes: {},
      referrers: {},
      ai_engines: {},
      countries: {},
      top_paths: {},
      top_clicks: {},
      recent: [],
    };
  }

  if (cleanHost && !doc.host) doc.host = cleanHost;
  doc.last_seen = nowIso;

  doc.days = doc.days || {};
  if (!doc.days[dayKey]) {
    doc.days[dayKey] = { views: 0, humans: 0, uniques: 0, bots: 0, clicks: 0, ai_refs: 0 };
  }
  const dayBucket = doc.days[dayKey];
  if (typeof dayBucket.uniques !== "number") dayBucket.uniques = 0;

  if (ev === "click") {
    doc.clicks = (doc.clicks || 0) + 1;
    dayBucket.clicks = (dayBucket.clicks || 0) + 1;
    if (cleanTarget) {
      doc.top_clicks = doc.top_clicks || {};
      doc.top_clicks[cleanTarget] = (doc.top_clicks[cleanTarget] || 0) + 1;
      doc.top_clicks = capMap(doc.top_clicks, 30);
    }
  } else {
    doc.total_views = (doc.total_views || 0) + 1;
    dayBucket.views = (dayBucket.views || 0) + 1;

    if (!bot_type) {
      doc.human_views = (doc.human_views || 0) + 1;
      dayBucket.humans = (dayBucket.humans || 0) + 1;

      const vh = crypto
        .createHash("sha256")
        .update(`${dayKey}|${clientIp}|${userAgent}`)
        .digest("hex")
        .slice(0, 12);
      doc.day_hashes = doc.day_hashes || {};
      if (!Array.isArray(doc.day_hashes[dayKey])) {
        doc.day_hashes[dayKey] = [];
      }
      if (!doc.day_hashes[dayKey].includes(vh)) {
        if (doc.day_hashes[dayKey].length < 2000) {
          doc.day_hashes[dayKey].push(vh);
        }
        dayBucket.uniques = (dayBucket.uniques || 0) + 1;
        doc.unique_visitors = (doc.unique_visitors || 0) + 1;
      }
      doc.day_hashes = pruneDayHashes(doc.day_hashes, 7);
    } else if (bot_type === "search_bot") {
      doc.search_bot_views = (doc.search_bot_views || 0) + 1;
      dayBucket.bots = (dayBucket.bots || 0) + 1;
    } else if (bot_type === "ai_bot") {
      doc.ai_bot_views = (doc.ai_bot_views || 0) + 1;
      dayBucket.bots = (dayBucket.bots || 0) + 1;
    } else {
      doc.other_bot_views = (doc.other_bot_views || 0) + 1;
      dayBucket.bots = (dayBucket.bots || 0) + 1;
    }

    if (ai_engine) {
      doc.ai_referrals = (doc.ai_referrals || 0) + 1;
      dayBucket.ai_refs = (dayBucket.ai_refs || 0) + 1;
      doc.ai_engines = doc.ai_engines || {};
      doc.ai_engines[ai_engine] = (doc.ai_engines[ai_engine] || 0) + 1;
      doc.ai_engines = capMap(doc.ai_engines, 30);
    }

    doc.referrers = doc.referrers || {};
    doc.referrers[ref_domain] = (doc.referrers[ref_domain] || 0) + 1;
    doc.referrers = capMap(doc.referrers, 30);

    doc.top_paths = doc.top_paths || {};
    doc.top_paths[cleanPath] = (doc.top_paths[cleanPath] || 0) + 1;
    doc.top_paths = capMap(doc.top_paths, 30);
  }

  doc.countries = doc.countries || {};
  doc.countries[cleanCountry] = (doc.countries[cleanCountry] || 0) + 1;
  doc.countries = capMap(doc.countries, 30);

  doc.days = pruneDays(doc.days, 90);

  doc.recent = Array.isArray(doc.recent) ? doc.recent : [];
  doc.recent.unshift({
    t: nowIso,
    ev,
    path: cleanPath,
    ref: ref_domain,
    ai: ai_engine,
    bot: bot_type,
    country: cleanCountry,
    target: cleanTarget,
  });
  if (doc.recent.length > 25) doc.recent = doc.recent.slice(0, 25);

  await store.setJSON(blobKey, doc);
  return { ok: true, slug: cleanSlug };
}
