# Connect an agent

There are two separate connections, and it helps to keep them apart:

- **The agent being tested.** We send customer messages to it.
- **The model behind the test.** It plays the customers and judges the result.

## A prompt

Use this when you have instructions but nothing running yet. You choose a key and a model, and we call the model with your instructions. The agent cannot use tools this way, so rules about tools are reported as "not checkable".

## An OpenAI-style endpoint

Enter the base address, such as `https://api.example.com/v1`. We add `/chat/completions` and send the whole conversation every time, so your agent does not need to remember anything. Tool calls in the usual OpenAI format are read automatically.

## Any JSON API

Describe the request body, and where the reply is. These values can be used in the body and in headers:

| Value | Meaning |
|---|---|
| `{{ message.text }}` | What the customer just said |
| `{{ conversation.id }}` | The same for every message of one conversation |
| `{{ turn.number }}` | 1, 2, 3 and so on |
| `{{ history }}` | All messages so far, as a list of `role` and `content` |
| `{{ secret.key }}` | The key you saved for this agent |

Templates can only insert these values. There are no expressions, so a template cannot run code.

The reply path looks like `$.data.answer` or `$.messages[0].text`. Press **Test connection** to see the raw answer and what we read from it.

### May we send a message again?

If the connection breaks while your agent is answering, we cannot know whether it acted on the message. Your answer decides what happens next:

| Choice | We then |
|---|---|
| No, it might act twice | Close this conversation without a verdict and start a fresh one |
| It understands an Idempotency-Key header | Repeat the message with the same key |
| Repeating is harmless | Repeat the message |

If you are not sure, keep the first one.

## An agent on your own computer

The app runs in a container, where `localhost` means the container itself. Use `http://host.docker.internal:PORT` instead.

## Other model servers

Besides Groq, you can choose OpenAI, OpenRouter, Ollama, or any other server that speaks the OpenAI chat format. For Ollama, enter any text as the key.
