// Cloudflare Turnstile: shows that a visitor is a person. It loads only when
// it is needed, and it is the only script we take from elsewhere.
//
// Passing it does two things: it gives a token for one live run, and it sets a
// cookie that lets this visitor through the firewall rule in front of /api/.
import { ApiError } from "./api.ts";

type Turnstile = { render(el: HTMLElement, options: Record<string, unknown>): string; remove(id: string): void };
declare global { interface Window { turnstile?: Turnstile } }

const SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
const TRIES = 3;
const problem = (text: string) => new ApiError(text, 0, true);
const notLoaded = () => problem("The check that you are a person did not load. An ad blocker may have stopped it.");

// Turnstile tries again by itself after these, so one of them is not the end.
// https://developers.cloudflare.com/turnstile/troubleshooting/client-side-errors/error-codes/
export const mayPass = (code: string) => /^(300|600|1106|200500)/.test(code);

function load(): Promise<Turnstile> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(notLoaded()));
    script.onerror = () => reject(notLoaded());
    document.head.append(script);
  });
}

// `onAsk` is called when the visitor has to tick a box. Most never see one.
export async function personToken(siteKey: string, onAsk: () => void = () => undefined): Promise<string> {
  const turnstile = await load();
  const box = document.getElementById("person-check");
  if (!box) throw notLoaded();
  return new Promise((resolve, reject) => {
    let id: string | undefined, errors = 0;
    const finish = (then: () => void) => { clearTimeout(timer); if (id) turnstile.remove(id); then(); };
    const giveUpAfter = (ms: number, text: string) => setTimeout(() => finish(() => reject(problem(text))), ms);
    let timer = giveUpAfter(60_000, "The check that you are a person took too long.");
    id = turnstile.render(box, {
      sitekey: siteKey, action: "start-run", appearance: "interaction-only", theme: "light",
      "before-interactive-callback": () => { clearTimeout(timer); timer = giveUpAfter(5 * 60_000, "The box was not ticked in time."); onAsk(); },
      callback: (token: string) => finish(() => resolve(token)),
      "error-callback": (code: unknown) => {
        if (++errors < TRIES && mayPass(String(code))) return true;
        finish(() => reject(problem(`Cloudflare could not confirm that you are a person (code ${String(code)}). Another browser may work.`)));
        return true;
      },
    });
  });
}
