# No framework on Cloudflare

## Why a decision was needed

The first design used FastAPI in both editions. Cloudflare's free plan allows 10 ms of CPU time for an HTTP request, which is little for Python with a framework and input validation.

## What we chose

The public edition handles its two routes in one small file, and the shared core has no dependencies at all.

## What else was possible

- **FastAPI in the Worker.** Officially supported and the same as the local edition, but the CPU limit is a real risk for two routes.
- **A Worker in TypeScript.** Fast, but the product's rules would exist in two languages.

## What it costs

Input checks are written by hand there. That is acceptable for one field and a token, and would not be for a large API.

## When we would choose differently

If the public edition grows many routes, or moves to a paid plan, use FastAPI there as well.
