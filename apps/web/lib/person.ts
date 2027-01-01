// Cloudflare Turnstile: shows that a visitor is a person. It loads only when
// somebody starts a run, and it is the only script we take from elsewhere.
import { ApiError } from "./api";

type Turnstile = { render(el: HTMLElement, options: Record<string, unknown>): string; remove(id: string): void };
declare global { interface Window { turnstile?: Turnstile } }

const SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
const failed = () => new ApiError("The check that you are a person did not load. Here is a recorded run instead.", 0, true);

function load(): Promise<Turnstile> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(failed()));
    script.onerror = () => reject(failed());
    document.head.append(script);
  });
}

export async function personToken(siteKey: string): Promise<string> {
  const turnstile = await load();
  const box = document.getElementById("person-check");
  if (!box) throw failed();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => finish(() => reject(failed())), 90_000);
    const finish = (then: () => void) => { clearTimeout(timer); turnstile.remove(id); then(); };
    const id = turnstile.render(box, {
      sitekey: siteKey, action: "start-run", appearance: "interaction-only",
      callback: (token: string) => finish(() => resolve(token)),
      "error-callback": () => { finish(() => reject(failed())); return true; },
    });
  });
}
