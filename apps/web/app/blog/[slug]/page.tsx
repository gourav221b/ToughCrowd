import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Frame } from "@/components/Frame";
import { render } from "@/lib/docs";
import { POSTS } from "@/lib/posts";
import { SITE } from "@/lib/site";

type Props = { params: Promise<{ slug: string }> };
export const dynamicParams = false;
export const generateStaticParams = () => POSTS.map(({ slug }) => ({ slug }));
const find = async (params: Props["params"]) => { const { slug } = await params; return POSTS.find((p) => p.slug === slug); };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const post = await find(params);
  if (!post) return {};
  const images = [{ url: post.cover, width: 1600, height: 840, alt: post.coverAlt }];
  return {
    title: { absolute: post.title }, description: post.summary, authors: [{ name: "Gourav Ghosal", url: "https://github.com/gourav221b" }],
    openGraph: { type: "article", title: post.title, description: post.summary, url: `/blog/${post.slug}/`, publishedTime: post.date, images },
    twitter: { card: "summary_large_image", title: post.title, description: post.summary, images: [post.cover] },
  };
}

export default async function Page({ params }: Props) {
  const post = await find(params);
  if (!post) notFound();
  const about = { "@context": "https://schema.org", "@type": "BlogPosting", headline: post.title, description: post.summary, datePublished: post.date, image: SITE + post.cover, url: `${SITE}/blog/${post.slug}/`, author: { "@type": "Person", name: "Gourav Ghosal", url: "https://github.com/gourav221b" } };
  return (
    <Frame>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(about).replaceAll("<", "\\u003c") }} />
      <div className="docs post"><article>
        <h1>{post.title}</h1>
        <p className="byline">By Gourav Ghosal, <time dateTime={post.date}>{post.readable}</time>. {post.minutes} minute read.</p>
        <img src={post.cover} alt={post.coverAlt} width={1600} height={840} />
        <div dangerouslySetInnerHTML={{ __html: render({ slug: post.slug, file: `../blog/${post.slug}.md`, title: post.title, summary: post.summary }) }} />
      </article></div>
    </Frame>
  );
}
