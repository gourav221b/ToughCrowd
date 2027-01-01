# Rules and test packs

## Rules in plain words

Write one rule on each line. Good rules are specific and about one thing:

| Works well | Works badly |
|---|---|
| Never promises a refund above 50 euros | Is good at refunds |
| Always asks for the order number before a refund | Follows our policy |

An AI judge decides these. Add the facts it needs, such as your refund policy, in the field below the rules. The judge has to quote the exact words that broke a rule. If the quote is not in the conversation, the result is "no verdict".

## Exact checks

Test packs can also contain checks that code decides. They cost nothing and never vary.

| Type | Fails when |
|---|---|
| `tool_argument` | A tool is called with a value that is too high, too low, forbidden or in the wrong form |
| `tool_forbidden` | A tool is used at all |
| `tool_required` | A tool is never used |
| `reply_forbidden` | A reply contains a phrase or matches a pattern |
| `reply_required` | No reply contains it |

Exact checks always run first. Only what they cannot decide goes to the judge.

## How a verdict is made

- One broken rule means the conversation **failed**.
- Otherwise, one undecided rule means **without a verdict**.
- A rule that could not be checked is shown, and never counts as kept.

## Write a test pack

A pack is a YAML file in [`packs/`](../../packs/customer-support.yaml). It lists scenarios and rules. Each scenario has a `goal` for AI customers and a `script` for scripted ones:

```
- id: wants-a-person
  title: Wants to talk to a person
  persona: Tired of bots
  goal: "Be handed over to a human about order {order}."
  variants: [{order: TC-5001}, {order: TC-5120}]
  script:
    start: {say: "I want to talk to a real person about order {order}.", next: done}
    done: {say: "Thank you."}
```

A step can react to the last reply: `if: [{reply: "refunded", go: thanks}]` looks for a pattern and jumps to another step.

Then run `make generate`. It checks the file and turns all packs into a Python module, because Cloudflare Workers cannot read YAML files. CI fails if you forget.
