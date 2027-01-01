# A static website

## Why a decision was needed

The same website must work from Cloudflare and from a local container.

## What we chose

Next.js builds plain files. Everything that changes is loaded in the browser.

## What else was possible

- **Server rendering.** Faster first data on the run page, but it needs a server in both editions and uses the scarce CPU time on Cloudflare.

## What it costs

No server actions and no pages that need a login on the server. Search engines still get full pages for the home page and the docs. Each page gets its own content security policy with the hashes of its scripts.

## When we would choose differently

If public reports should be found by search engines, those pages need to be rendered ahead or on a server.
