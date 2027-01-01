# What happens when it breaks

Each row has a test. Most are in [`test_runs.py`](../../apps/backend/tests/test_runs.py) and run on both databases.

| What goes wrong | What happens | Test |
|---|---|---|
| A worker dies before it calls the agent | The lease ends and another worker continues | `test_a_lost_worker_does_not_lose_the_conversation` |
| A worker dies after it called the agent | A repeat if that is safe, otherwise a fresh conversation | `test_crash_after_sending_never_sends_twice`, `test_crash_after_sending_repeats_with_the_same_key_when_safe` |
| A worker is so slow that it loses its lease | Its late result is ignored | `test_a_worker_that_lost_its_lease_changes_nothing` |
| A message arrives twice, or late | The second claim fails | `test_duplicate_delivery_takes_one_turn` |
| A message is lost | The dispatcher sends it again after 30 seconds | `test_dispatch_respects_concurrency_and_shares_between_workspaces` |
| The agent refuses the connection | Three tries with growing pauses, then no verdict | `test_refused_connection_is_retried_then_given_up` |
| The agent does not answer in time | No repeat, because it may have acted | `test_timeout_is_not_retried_when_the_agent_may_have_acted` |
| The agent stays down | After five lost conversations the whole run stops | `test_unreachable_agent_stops_the_run_early` |
| A rate limit is reached | The conversation waits and keeps its message | `test_rate_limit_waits_and_keeps_the_message` |
| A daily limit is reached | It stops and says so, instead of waiting for hours | `test_daily_limit_stops_instead_of_waiting_for_hours` |
| The judge invents a quote | Its verdict is thrown away | `test_judge_needs_a_real_quote` |
| Many calls try to spend the last tokens | Only as many as fit are allowed | `test_parallel_reservations_cannot_overspend` |
| The relay dies after publishing | The event is published twice. Readers only send a nudge, so nothing changes | `test_outbox_hands_over_each_event_once` covers the normal path |
| A browser loses its connection | It asks for everything after the last event it saw | `test_events_are_numbered_without_gaps_and_can_be_replayed` |
| A worker is killed during a real run | The run finishes with the right result | `test_demo_over_websocket_survives_a_killed_worker` |

## Not handled

- **Postgres is gone.** Everything waits and continues when it is back. Without backups, a lost disk means lost runs.
- **A bug that always crashes on one conversation.** The dispatcher offers it again after every lease. There is no limit on such attempts yet.
- **The agent acts on a message although its server answered with an error.** We cannot see that.
