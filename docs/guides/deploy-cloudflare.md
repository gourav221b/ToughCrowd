# Deploy the public edition

This puts the demo online with Cloudflare's free plan. You need a domain that is managed in your Cloudflare account.

## 1. Measure CPU time first

The free plan allows 10 ms of CPU time for an HTTP request. Our tests in the same Python build look good, but only Cloudflare itself can confirm it. Deploy a temporary copy:

```
make cloudflare-trial
node deploy/cloudflare/smoke.mjs https://toughcrowd-trial.YOUR-NAME.workers.dev
```

In the Cloudflare dashboard, open the Worker and look at **CPU time**. Requests should stay under 10 ms, and there should be no "Exceeded CPU limit" errors. Then delete the temporary copy:

```
cd deploy/cloudflare && uv run pywrangler delete --name toughcrowd-trial
```

The copy uses Cloudflare's public test keys, which let everybody through. It allows 10 runs a day. Do not leave it online.

## 2. Create a Turnstile widget

In the dashboard, open **Turnstile** and add a widget for your hostname.

- Switch **pre-clearance** on, with the level "Managed".
- Replace the site key in [`wrangler.jsonc`](../../deploy/cloudflare/wrangler.jsonc), and check the hostname in `routes`.

Then store the two secrets. Nobody needs to see or copy the first one:

```
cd deploy/cloudflare
python3 -c "import secrets; print(secrets.token_hex(32))" | uv run pywrangler secret put SIGNING_SECRET
uv run pywrangler secret put TURNSTILE_SECRET
```

## 3. Add the firewall rule

This is the rule that matters most. Every request that reaches a Worker counts against your account's daily allowance, even if our code refuses it. A firewall rule answers before the Worker starts.

Open **Security rules** for your domain and create a custom rule:

- **Expression:** `(http.host eq "toughcrowd.devgg.in" and starts_with(http.request.uri.path, "/api/"))`
- **Action:** Managed Challenge

Create a second rule with the same expression and the action **Block**, and leave it **switched off**. This is your emergency switch: it stops the API while the pages and the recorded run stay online.

If your one free rate-limiting rule is already used for another site, add this hostname to its expression with `or` instead of replacing it.

## 4. Deploy

```
make cloudflare-deploy
```

Or let Cloudflare deploy every push to `main`. Open the Worker, then **Settings** and **Build**, connect your repository and set:

- **Build command:** `make cloudflare-build`
- **Deploy command:** `cd deploy/cloudflare && uv run pywrangler deploy`
- **Variables:** `SKIP_DEPENDENCY_INSTALL=1`, `NODE_VERSION=22` and `PNPM_VERSION=10.28.0`

No Cloudflare token has to be stored on GitHub this way.

Open the site in a private window and play one run. Then check from a terminal that the firewall works. This should be challenged, and should not appear in the Worker's request count:

```
curl -i https://toughcrowd.devgg.in/api/runs/test
```

## Limits and switches

These are in `wrangler.jsonc`. A change needs a deploy, which takes seconds.

| Setting | Default | Meaning |
|---|---|---|
| `VISITOR_RUNS` | `on` | `off` shows recorded runs only |
| `SITE_RUNS_PER_DAY` | 60 | Live runs for the whole site |
| `VISITOR_RUNS_PER_DAY` | 3 | Live runs for one visitor |

One run writes about 620 rows. The free plan allows 100,000 a day for the whole account, so 60 runs use a little over a third.
