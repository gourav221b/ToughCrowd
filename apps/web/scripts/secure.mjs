// Give every page its own Content-Security-Policy after the build.
//
// Next.js puts small scripts inside each page. We list the exact hash of each
// one, so any other script, such as one an attacker managed to inject, will not
// run. Headers carry the parts of the policy that a page cannot set for itself.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const OUT = new URL("../out/", import.meta.url).pathname;
const TURNSTILE = "https://challenges.cloudflare.com";
const pages = readdirSync(OUT, { recursive: true }).filter((f) => f.endsWith(".html"));

for (const page of pages) {
  const path = join(OUT, page);
  const html = readFileSync(path, "utf8");
  const hashes = new Set();
  for (const [, attributes, code] of html.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g))
    if (code && !/application\/ld\+json/.test(attributes)) hashes.add(`'sha256-${createHash("sha256").update(code).digest("base64")}'`);
  const policy = [
    "default-src 'self'",
    `script-src 'self' ${TURNSTILE} ${[...hashes].join(" ")}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self' ws://localhost:* ws://127.0.0.1:*",
    `frame-src ${TURNSTILE}`,
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
  ].join("; ");
  if (!html.includes("<head>")) throw new Error(`no <head> in ${page}`);
  writeFileSync(path, html.replace("<head>", `<head><meta http-equiv="Content-Security-Policy" content="${policy}"/>`));
}

const shared = "frame-ancestors 'none'; object-src 'none'; base-uri 'none'";
writeFileSync(join(OUT, "csp.txt"), shared);
writeFileSync(join(OUT, "_headers"), `/*
  Content-Security-Policy: ${shared}
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()
  Strict-Transport-Security: max-age=31536000
  Cross-Origin-Opener-Policy: same-origin

/_next/static/*
  Cache-Control: public, max-age=31536000, immutable
`);
console.log(`secured ${pages.length} pages`);
