import Link from "next/link";
import type { ReactNode } from "react";
import { REPO } from "@/lib/site";

// Nine people, one of them difficult.
const Mark = () => <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">{[4, 12, 20].flatMap((y) => [4, 12, 20].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r={3} fill={x === 20 && y === 4 ? "var(--fail)" : "currentColor"} />))}</svg>;

export function Frame({ children }: { children: ReactNode }) {
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <header className="top"><div>
        <Link href="/" className="wordmark"><Mark />Tough Crowd</Link>
        <nav aria-label="Main"><Link href="/how-it-works/">How it works</Link><Link href="/agents/">Test your agent</Link><Link href="/docs/">Docs</Link><a href={REPO}>GitHub</a></nav>
      </div></header>
      <main id="main">{children}</main>
      <footer className="end"><div><p>Open source under Apache-2.0. Built by <a href="https://github.com/gourav221b">Gourav</a>.</p><p><Link href="/blog/difficult-customers-for-ai-agents/">The story behind it</Link></p><p><Link href="/docs/security/">How keys and data are handled</Link></p></div></footer>
    </>
  );
}
