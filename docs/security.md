# Keys, data and abuse

## Your keys

- Each key is encrypted with its own random key, which is encrypted with the master key from your `.env` file.
- The provider and its address are part of the encryption. If somebody changes the address in the database, the key no longer opens, so it cannot be sent to the wrong place.
- Keys are never shown again, never logged, and never put into messages or events.
- Through the API, a key can be saved for one run only. It is deleted when that run ends.
- Keys in `.env` are plain text. Protect that file.

Use a separate key with a low limit for testing. Somebody who controls your computer can read everything on it, including the master key.

## Your data

Conversations are stored in your own Postgres. They are sent to the model provider you choose, because a model plays the customer and the judge. Nothing is sent to us.

The **How it works** page needs the steps of each conversation. They include prompts and replies, never keys, and they stay in your own Redis for an hour. Set `FEATURE_STEPS=false` to keep none.

The public site stores demo runs for a day. It recognises visitors with a keyed hash of their address that changes daily, and it does not store the address in its database. Cloudflare handles the traffic and has its own logs.

## The local edition has no login

It listens on your computer only, and it refuses requests from other websites and from unknown host names. Do not put it on the internet as it is. On a shared server, add a login in front, set `ALLOWED_HOSTS`, and set `ALLOW_PRIVATE_TARGETS=false`.

## Addresses you enter

A server that calls any address it is given can be used to reach private systems. [`SafeHttp`](../apps/backend/src/toughcrowd/adapters/local/safe_http.py) looks up the name, refuses private results, and connects to exactly the address it checked. It follows no redirects and stops after 64 KB.

With `ALLOW_PRIVATE_TARGETS=true`, which is the default on your own computer, private addresses are allowed so that you can test a local agent. Cloud metadata addresses are refused even then.

## Agents that fight back

A tested agent can answer with anything. Replies are shown as plain text. The judge gets them as data, has no tools, and must quote its evidence. An agent could still talk a judge into a wrong "followed". Exact checks cannot be talked into anything, so use them for what matters most.

## The public site

| Layer | Stops |
|---|---|
| Pages are plain files | Ordinary visitors using up the allowance |
| Firewall rule that needs a passed person check | Scripts, before they count |
| Turnstile token, checked on the server | Requests that skip the page |
| One strict counter for the whole site | More runs than planned, even at the same moment |
| Sealed run addresses | Creating storage by guessing |

Visitors choose a sample bot and nothing else. The site has no model key and calls no agents, so there is little to take.

It cannot resist a large attack by many real browsers. Then it shows recorded runs until the next day. Cloudflare's free limits are shared by all sites in one account.

## Not built yet

Sign-in, and proof that a user owns an agent. Both are needed before strangers may connect agents to a shared installation.

Found a problem? See [`SECURITY.md`](../SECURITY.md).
