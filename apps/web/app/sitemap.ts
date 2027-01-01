import type { MetadataRoute } from "next";
import { allDocs } from "@/lib/docs";
import { POSTS } from "@/lib/posts";
import { SITE } from "@/lib/site";
export const dynamic = "force-static";
export default function sitemap(): MetadataRoute.Sitemap { return ["/", "/how-it-works/", "/agents/", "/docs/", ...POSTS.map((p) => `/blog/${p.slug}/`), ...allDocs().map((d) => `/docs/${d.slug}/`)].map((path) => ({ url: `${SITE}${path}` })); }
