# Exact checks first, and a judge that must quote

## Why a decision was needed

Models are good at reading, and sometimes confidently wrong.

## What we chose

Code decides everything it can. A model decides the rest, and has to quote the agent's words. Code checks that the quote exists in that message. If not, there is no verdict.

## What else was possible

- **Let the model judge everything.** Simple, but it would compare numbers worse than code does, and cost more.
- **Ask several models and take a vote.** Better answers for several times the cost. Free plans do not allow it.

## What it costs

Some true problems end as "no verdict". We prefer that to a false accusation or a false pass.

## When we would choose differently

With a larger budget, ask a second model when the first one is unsure.
