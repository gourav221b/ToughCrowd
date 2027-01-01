import type { MetadataRoute } from "next";
import { allDocs } from "@/lib/docs";
import { SITE } from "@/lib/site";
export const dynamic = "force-static";
export default function sitemap(): MetadataRoute.Sitemap { return ["/", "/how-it-works/", "/agents/", "/docs/", ...allDocs().map((d) => `/docs/${d.slug}/`)].map((path) => ({ url: `${SITE}${path}` })); }
