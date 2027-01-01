import type { NextConfig } from "next";

// A static site: it works the same from Cloudflare's file servers and from the
// local API, and there is no server code here to attack.
const config: NextConfig = { output: "export", trailingSlash: true, poweredByHeader: false, images: { unoptimized: true } };
export default config;
