import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { Marked } from "marked";
import { REPO } from "./site";

const DOCS = join(process.cwd(), "../../docs");
type Entry = { slug: string; file: string; title: string; summary: string };
export type Group = { title: string; pages: Entry[] };

export const groups = (): Group[] => JSON.parse(readFileSync(join(DOCS, "contents.json"), "utf8"));
export const allDocs = (): Entry[] => groups().flatMap((g) => g.pages);

const escape = (text: string) => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const anchor = (text: string) => text.toLowerCase().replace(/<[^>]+>|&\w+;/g, "").replace(/[^\w\s-]/g, "").trim().replace(/\s+/g, "-");

// The docs are our own Markdown files. Links between files become links between
// pages, and links to code go to the repository.
export function render(entry: Entry): string {
  const path = join(DOCS, entry.file);
  if (!existsSync(path)) throw new Error(`docs/contents.json lists a missing file: ${entry.file}`);
  const here = join("docs", entry.file, "..");
  const marked = new Marked({
    renderer: {
      link({ href, tokens }) {
        const text = this.parser.parseInline(tokens);
        if (/^(https?:|#|mailto:)/.test(href)) return `<a href="${escape(href)}">${text}</a>`;
        const [file = "", hash] = href.split("#");
        const target = join(here, file);
        const page = allDocs().find((d) => join("docs", d.file) === target);
        const url = page ? `/docs/${page.slug}/${hash ? `#${hash}` : ""}` : `${REPO}/blob/main/${target}`;
        return `<a href="${escape(url)}">${text}</a>`;
      },
      heading({ tokens, depth }) {
        const text = this.parser.parseInline(tokens);
        return depth === 1 ? "" : `<h${depth} id="${anchor(text)}">${text}</h${depth}>`;
      },
      code({ text, lang }) {
        return lang === "mermaid" ? `<figure class="diagram" data-diagram="${escape(text)}"><pre tabindex="0"><code>${escape(text)}</code></pre></figure>` : `<pre tabindex="0"><code>${escape(text)}</code></pre>`;
      },
      table(token) {
        const cells = (row: typeof token.header, tag: string) => row.map((c) => `<${tag}>${this.parser.parseInline(c.tokens)}</${tag}>`).join("");
        return `<div class="scroll" tabindex="0"><table><thead><tr>${cells(token.header, "th")}</tr></thead><tbody>${token.rows.map((r) => `<tr>${cells(r, "td")}</tr>`).join("")}</tbody></table></div>`;
      },
      html: ({ text }) => escape(text),
    },
  });
  return marked.parse(readFileSync(path, "utf8"), { async: false });
}
