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

// `onAsk` is called when the visitor has to tick a box. Most never see one.
export async function personToken(siteKey: string, onAsk: () => void): Promise<string> {
  const turnstile = await load();
  const box = document.getElementById("person-check");
  if (!box) throw failed();
  return new Promise((resolve, reject) => {
    let timer = setTimeout(() => finish(() => reject(failed())), 60_000);
    const wait = () => {
      clearTimeout(timer);
      timer = setTimeout(() => finish(() => reject(new ApiError("The box was not ticked in time. Here is a recorded run. Press the button to try a live one again.", 0, true))), 5 * 60_000);
      onAsk();
    };
    const finish = (then: () => void) => { clearTimeout(timer); turnstile.remove(id); then(); };
    const id = turnstile.render(box, {
      sitekey: siteKey, action: "start-run", appearance: "interaction-only", theme: "light",
      "before-interactive-callback": wait,
      callback: (token: string) => finish(() => resolve(token)),
      "error-callback": () => { finish(() => reject(failed())); return true; },
    });
  });
}
