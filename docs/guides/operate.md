# When something is wrong

Logs are one JSON object per line. `process_name` and `conversation_id` tell you where to look. Keys and messages are never logged.

| You see | Likely reason | What to do |
|---|---|---|
| The app stops at once with a sentence about a setting | A setting is missing or does not fit the others | Do what the sentence says. All settings are checked before anything starts |
| A run stays at "0 finished" | The dispatcher or the workers are not running | `docker compose ps`, then the logs of `dispatcher` and `simulation` |
| Everything waits a long time | The model's rate limit | This is normal on a free plan. Use fewer conversations, or raise `MODEL_REQUESTS_PER_MINUTE` if your plan allows it |
| "refused the API key" | The key is wrong or was deleted | Save a new key |
| "rate limit was reached. Try again later." | A daily limit | Wait for the next day, or use another model |
| "could not be used: no text at ..." | The reply path is wrong | Press **Test connection** and compare the path with the raw answer |
| The live view says it lost the connection | The API restarted | Nothing is lost. The page reconnects and catches up |
| Messages pile up in Kafka | Too few simulation workers | `docker compose up -d --scale simulation=4` |

## Look into the database

```
docker compose exec postgres psql -U toughcrowd
```

Conversations that are stuck, and why:

```
SELECT status, count(*), min(next_at), max(lease_until) FROM conversations GROUP BY status;
```

Events that have not been published. This should be close to zero:

```
SELECT count(*) FROM events WHERE published = 0;
```

## The public site

- **Too many requests:** switch the emergency firewall rule on. See [the deploy guide](deploy-cloudflare.md).
- **Recorded runs only:** today's live runs are used up. They come back at 00:00 UTC.
