import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Diagrams } from "@/components/Diagrams";
import { Frame } from "@/components/Frame";
import { allDocs, groups, render } from "@/lib/docs";

type Props = { params: Promise<{ slug?: string[] }> };
export const dynamicParams = false;
export const generateStaticParams = () => [{ slug: [] }, ...allDocs().map((d) => ({ slug: d.slug.split("/") }))];

const find = async (params: Props["params"]) => { const slug = (await params).slug?.join("/"); return slug ? allDocs().find((d) => d.slug === slug) : undefined; };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const doc = await find(params);
  return doc ? { title: doc.title, description: doc.summary } : { title: "Documentation", description: "Guides, system design and code walkthroughs for Tough Crowd." };
}

export default async function Page({ params }: Props) {
  const doc = await find(params);
  if (!doc && (await params).slug?.length) notFound();
  return (
    <Frame>
      <div className="docs">
        <nav aria-label="Documentation">{groups().map((g) => <section key={g.title}><h2>{g.title}</h2><ul>{g.pages.map((p) => <li key={p.slug}><Link href={`/docs/${p.slug}/`} aria-current={p.slug === doc?.slug ? "page" : undefined}>{p.title}</Link></li>)}</ul></section>)}</nav>
        {doc ? <article><h1>{doc.title}</h1><div dangerouslySetInnerHTML={{ __html: render(doc) }} /><Diagrams key={doc.slug} /></article>
          : <article><h1>Documentation</h1>{groups().map((g) => <section key={g.title}><h2>{g.title}</h2><dl>{g.pages.map((p) => <div key={p.slug}><dt><Link href={`/docs/${p.slug}/`}>{p.title}</Link></dt><dd>{p.summary}</dd></div>)}</dl></section>)}</article>}
      </div>
    </Frame>
  );
}
