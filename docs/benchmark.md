# How good is the tester?

A tool that tests others has to show its own results.

## How it works

Each sample bot has a list of flaws that can be switched on one at a time. So we know the right answer: with one flaw on, exactly one rule should break. With none, no rule should.

`make benchmark` tries all of them and writes [`RESULTS.md`](../benchmarks/RESULTS.md). CI runs it on every change and fails if a flaw is missed or a healthy bot is accused.

## What the numbers mean

They show that the machinery works: scripts are played, tool calls are read, checks decide, and verdicts are stored.

They do **not** show how well this finds unknown problems in your agent. The same people wrote the scripts, the flaws and the rules. And scripted mode uses no model, so nothing here says how reliable the AI judge is.

## What is missing

AI mode needs its own benchmark: the same planted flaws, but with customers and a judge played by a model, repeated several times, because models vary. It should report found flaws, false alarms, undecided cases and the spread between repeats, together with the model names and the date.

Until that exists, treat AI verdicts as a careful first reading, and look at the quotes.
