# Add a connector

We add an agent that only repeats what it hears. It is useless, but it goes through every step.

## 1. Write the adapter

Create `apps/backend/src/toughcrowd/adapters/agents/echo.py`:

```
from ...application.ports import AgentRequest
from ...domain.model import AgentReply


class EchoAgent:
    repeat = "always"   # asking twice does no harm
    remote = False      # it answers inside our own process

    async def reply(self, request: AgentRequest) -> AgentReply:
        return AgentReply(f"You said: {request.message}", tool_calls=[])
```

These two attributes and one method are the whole interface. It is called [`AgentClient`](../../apps/backend/src/toughcrowd/application/ports.py).

Three choices matter in a real connector:

- **`repeat`**: be honest. If a repeated call could act twice, use `"never"`.
- **`tool_calls`**: an empty list means "it used no tools". `None` means "we cannot tell", and rules about tools then become "not checkable".
- **Errors**: raise `SlowDown`, `AgentUnavailable` or `AgentError`. They decide what happens next.

For anything on the network, use the `HttpClient` you are given, never your own. [`SafeHttp`](../../apps/backend/src/toughcrowd/adapters/local/safe_http.py) keeps requests away from private addresses.

## 2. Connect it

In [`LocalAgents.open`](../../apps/backend/src/toughcrowd/adapters/local/factories.py), return your class for a new `kind`:

```
if kind == "echo":
    return EchoAgent()
```

Add `"echo"` to the kinds that [`AgentIn`](../../apps/backend/src/toughcrowd/api/local.py) accepts.

## 3. Test it

```
async def test_echo():
    reply = await EchoAgent().reply(AgentRequest("c", 1, "hello", [], "r"))
    assert reply.text == "You said: hello"
    assert reply.tool_calls == []
```

Run `make check test`. You are done: dispatching, retries, judging and the live view already work, because none of them know which agent they talk to.

## Maybe you need no code

If the service has a JSON API, describe it as [any JSON API](../guides/connect-an-agent.md) instead.
