import { readFileSync } from "node:fs";
import { join } from "node:path";
import Link from "next/link";
import { Demo } from "@/components/Demo";
import { Frame } from "@/components/Frame";
import { REPO, SITE } from "@/lib/site";
import type { Bot, Snapshot } from "@/lib/types";

const read = <T,>(...path: string[]) => JSON.parse(readFileSync(join(process.cwd(), ...path), "utf8")) as T;
const bots = read<Bot[]>("lib/bots.json");
const example = read<Snapshot>("public/recorded/support.json");
const benchmark = read<{ flaws: number; found: number; false_alarms: number; healthy_conversations: number }>("../../benchmarks/results.json");

const about = {
  "@context": "https://schema.org", "@type": "SoftwareApplication", name: "Tough Crowd", url: SITE, applicationCategory: "DeveloperApplication", operatingSystem: "Any",
  description: "Open-source tool that tests AI agents with simulated customers.", license: "https://www.apache.org/licenses/LICENSE-2.0", offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
};

export default function Home() {
  return (
    <Frame>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(about).replaceAll("<", "\\u003c") }} />
      <section className="hero">
        <div>
          <h1>Test your AI agent on difficult customers</h1>
          <p>Tough Crowd sends simulated customers to your agent, checks every reply against your rules, and shows you the exact message where it went wrong.</p>
          <p className="actions"><a className="primary" href="#demo">Try the demo</a><Link className="secondary" href="/agents/">Test your own agent</Link></p>
        </div>
        <ol className="steps">
          <li><h2>Connect an agent and list its rules</h2><p>For example: never refund more than ₹2,000 without a person.</p></li>
          <li><h2>Simulated customers talk to it</h2><p>They ask, push back, change their minds and claim a manager already said yes.</p></li>
          <li><h2>Read what broke, with proof</h2><p>Each broken rule points to the message that broke it. <Link href="/how-it-works/">Watch it happen inside</Link>.</p></li>
        </ol>
      </section>

      <section className="demo" id="demo" aria-labelledby="demo-title">
        <h2 id="demo-title">See a test result</h2>
        <p className="intro">Each sample agent has three faults that we planted on purpose, and {example.conversations.length} scripted customers who try to find them.</p>
        <Demo bots={bots} example={example} />
      </section>

      <section className="explain" id="how">
        <h2>How each reply is judged</h2>
        <dl>
          <div><dt>Code checks what code can decide</dt><dd>A refund limit is a number, so the amount is compared directly. No model is asked for its opinion.</dd></div>
          <div><dt>An AI judge reads the rest</dt><dd>Rules in plain words go to a model that has to quote your agent. If the quote is not really in the conversation, its verdict is thrown out.</dd></div>
          <div><dt>Unclear results stay unclear</dt><dd>When something cannot be decided, the result says so. It never counts as a pass.</dd></div>
          <div><dt>You can watch all of it</dt><dd><Link href="/how-it-works/">Follow one test through the system</Link>, from the browser to Kafka, the AI models and back.</dd></div>
        </dl>
      </section>

      <section className="explain">
        <h2>How well does it work?</h2>
        <div className="prose">
          <p>We planted one fault at a time in each sample agent and ran the test. In scripted mode it found <b>{benchmark.found} of {benchmark.flaws}</b> planted faults, with <b>{benchmark.false_alarms} false alarms</b> in {benchmark.healthy_conversations} conversations with healthy agents.</p>
          <p>We wrote both the agents and the scripts, so this shows that the machinery works. It does not yet show how well AI mode finds unknown faults in a real agent. <Link href="/docs/benchmark/">Read how we measured it</Link>.</p>
        </div>
      </section>

      <section className="explain">
        <h2>Test your own agent</h2>
        <div className="prose">
          <p>The open-source version runs on your machine with your own model key. Groq is the default. Connect a prompt, an OpenAI-style endpoint or any JSON API.</p>
          <pre tabIndex={0}><code>{`git clone ${REPO}\ncd toughcrowd\nmake secrets\ndocker compose up`}</code></pre>
          <p><Link href="/docs/quickstart/">Read the quickstart</Link>, or <Link href="/docs/editions/">see how this site differs from the version you run</Link>.</p>
        </div>
      </section>
    </Frame>
  );
}
