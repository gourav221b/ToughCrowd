import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Metadata } from "next";
import Link from "next/link";
import { Frame } from "@/components/Frame";
import { Walkthrough } from "@/components/Walkthrough";
import type { Recording } from "@/lib/steps";

export const metadata: Metadata = { title: "How it works, step by step", description: "Watch one test travel through the browser, FastAPI, Postgres, Kafka, Redis and the AI models. Every step is a real recording, with the messages, prompts and verdicts." };
const recorded = JSON.parse(readFileSync(join(process.cwd(), "public/recorded/steps-ai.json"), "utf8")) as Recording;

export default function Page() {
  return (
    <Frame>
      <div className="page walk-page">
        <div className="page-head"><div><h1>Follow one test through the system</h1><p>Press a button in the browser, and this happens behind it. Each step was recorded from the running system and is slowed down here, so you can follow it.</p></div></div>
        <Walkthrough recorded={recorded} />
        <p className="walk-note">{recorded.stand_in && "In the AI recording, a small stand-in program wrote the models' answers, and Kafka was a test stand-in too. Everything around them is real: the prompts, the messages, the database work and the order of events. "}Several things happen at once in reality. Here, an update is shown right after the change that caused it.</p>
      </div>
      <section className="explain">
        <h2>Why so many parts?</h2>
        <dl>
          <div><dt>Postgres is the only truth</dt><dd>Kafka and Redis carry hints. If either loses a message, the work is late but never wrong.</dd></div>
          <div><dt>Any process can die</dt><dd>A worker holds a conversation for 90 seconds at most. After that, another one continues from what was saved. A test kills a worker in the middle of a run to prove it.</dd></div>
          <div><dt>The AI is boxed in</dt><dd>Code builds the prompts, limits the spending, checks every answer and can overrule the judge.</dd></div>
        </dl>
      </section>
      <section className="explain">
        <h2>Is this what runs on this site?</h2>
        <div className="prose"><p>It is what runs when you start the open-source version yourself. The public site does the same work on Cloudflare&rsquo;s free plan, where one small object per test replaces Kafka, Redis, Postgres and the workers. <Link href="/docs/editions/">Compare the two</Link>, or <Link href="/docs/follow-one-run/">follow one run in the code</Link>.</p></div>
      </section>
    </Frame>
  );
}
