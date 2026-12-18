# Returns Lab

An independent, public synthetic showcase of a fictional boutique. Lou answers in French, English or Japanese. **Use fictional examples only. Never enter personal details, identifiers or secrets.** Nothing is charged, refunded, shipped or sent to support. AI development tools assisted with implementation and test authoring; they are not runtime dependencies.

## Run

Use Python 3.12 and npm. Install `python -m pip install -r requirements-vertex.txt`, then `npm ci` and `npm run build`. The generated browser bundle is not committed. Set `VERTEX_PROJECT` and supply Application Default Credentials with access to the model in Vertex EU. Never put credentials in this repository or image. Start `python server.py` and open the printed loopback URL. The container uses the same runtime with a prebuilt bundle; set `APP_HTTPS_ORIGIN` to the exact public HTTPS origin.

Every spoken turn requires live, billable generation. There is no offline chat mode. `python -m unittest discover -s tests` uses a simulated Vertex client for conversation tests and the deterministic Python core for business regressions. No live project is needed for those tests.

Try “My polo pinches at the shoulders. How much time is left?”, then “And the sweater?” and “I’ll send it back”. Try describing an unusual fit, answering a clarification, or choosing the illustrated items. Switch language mid-return: controls and facts change, not the words already spoken. Enter sends, Shift+Enter adds a line and IME composition does not submit.

## Lou’s conversation thread

Lou leads with the answer. The interface emphasizes the first sentence without rewriting it. A native `details` ticket shows the item, status and deadline up front and expands to show conditions and calculations. Contextual actions precede the composer. This follows NN/g’s [chatbot design guidelines](https://www.nngroup.com/articles/ai-chatbots-design-guidelines/) and [Less Chat, More Answer](https://www.nngroup.com/articles/less-chat-more-answer/).

The UI uses `@assistant-ui/react` [Thread](https://github.com/assistant-ui/assistant-ui/blob/main/apps/docs/content/docs/primitives/thread.mdx), [Message](https://github.com/assistant-ui/assistant-ui/blob/main/apps/docs/content/docs/primitives/message.mdx) and [Composer](https://github.com/assistant-ui/assistant-ui/blob/main/apps/docs/content/docs/primitives/composer.mdx) primitives. Its [external store bridge](https://github.com/assistant-ui/assistant-ui/blob/main/apps/docs/content/docs/runtimes/custom/external-store.mdx) projects the existing turns as plain text. The composer owns the draft and `onNew` uses the same `/api/chat` path as shortcuts. A [local runtime](https://github.com/assistant-ui/assistant-ui/blob/main/apps/docs/content/docs/runtimes/custom/local-runtime.mdx) would introduce a second owner of conversation state. No assistant-ui cloud, telemetry or model adapter is configured.

Retry updates the same bubble. One scroll handler follows the end, starts tall answers at their first line and pauses for readers who scroll up or open a ticket. **Latest message** returns to the end. [AI Elements’ Message reference](https://github.com/vercel/ai-elements/blob/main/skills/ai-elements/references/message.md) informed the separation of content and actions. Its upstream guidance points to shadcn; neither is a dependency here.

With Playwright and Chromium already available, run `node tests/chat_browser.cjs` after building. This optional check serves the local bundle and intercepts all requests in the browser, including delayed synthetic responses and failures. It needs neither a running server nor Vertex access.

## One agent, one turn

[`lou_orchestrator`](lou_orchestrator/) follows the [ADK Python LLM agent example](https://github.com/google/adk-docs/blob/main/examples/python/snippets/agents/llm-agent/capital_agent.py) and [runtime](https://adk.dev/runtime/): one `LlmAgent`, a fresh `InMemorySessionService` session and one `Runner.run_async` invocation. The agent uses ADK's Gemini adapter with an explicit ADC Vertex client (`gemini-3.8-flash`, `eu`, `https://aiplatform.eu.rep.googleapis.com`, API v1). Unlike [manual Gen AI SDK generation](https://github.com/googleapis/python-genai/blob/main/README.md), ADK drives inference and emits the final event. The client configures transport; application code does not run a model/tool loop.

For four items, the [retail lookup pattern](https://github.com/google/adk-recipes/blob/main/contrib/python/retail-product-search/app/agent.py) needs only a local read before generation. Python calls the shared policy and supplies dates, remaining days and denial codes up front. The agent has no tools or write access. Its typed `output_schema` provides intent, focus, reason, decision, locale and conversational prose. ADK may use up to two model calls in the same run; a second call is not required. Only a genuine model STOP final with its own usage or response ID can answer. Intermediate responses and tool results cannot. There is no canned reply, response cache, automatic retry or lifetime attempt counter.

The server verifies focus, decision and stage before applying a turn. For an eligible item's timing or eligibility question, Lou puts `{remaining}` in the sentence. Python replaces just that marker with the verified localized duration. The original policy facts stay visible separately. Questions have a read-only output schema; a follow-up about another item inherits the topic or asks about eligibility. Inferred fit and color concerns require a specific clarification before adoption.

As in the [separate approval example](https://github.com/google/adk-python/blob/main/contributing/samples/workflows/request_input/README.md), approval is outside inference. ADK provides the model, session and event boundary without needing a second workflow framework. Production would need authenticated ownership, durable shared storage and operational privacy controls, not more agents.

## Conversation and confirmation

`POST /api/chat` with `{"action":"chat","locale":"en","message":"How long do I have for the polo?"}`. Reuse the returned `session`. Only `chat` takes text. `example` takes a public fixture key in `value`; `item` and `reason` take validated selection keys. These actions, `condition_ok`, `condition_no`, `resume`, `change` and `cancel` all invoke Lou. The server resolves shortcuts to public enums before inference. `present`, `reset` and `confirm` are silent UI operations. There is no public direct lookup or `start` route.

Only an explicit condition declaration or dedicated condition choice at the correct stage can issue a five-minute quote. A yes to a reason suggestion selects only that reason. **Only the confirmation button submits `confirm` with the current scoped token.** Typed assent never saves anything. Exact retries replay the receipt. Changing the request, canceling or resetting retires the review. SQLite is ephemeral per instance; scoped receipts expire 30 minutes after commit.

The fixture date is 2026-10-12 UTC. Delivery is day zero. NORTH allows 18 days and excludes chemical treatments; COAST allows 9 days and excludes fragrances. The polo has 8 days left through October 20, the cardigan closed October 11 and the sweater has 3 days left through October 15. Items must be undamaged and complete with accessories. These are not national policies.

## Privacy and operating limits

The tab keeps the conversation. Vertex receives the current screened fictional text (up to 240 characters) or shortcut, locale, minimal enum state and public policy facts, not prior messages, order records, identifiers, session keys, contact fields, quotes or receipts. The server rejects common contact, identifier and secret patterns before inference. Digits are rejected except for one short duration explicitly expressed in days, such as “Do I have 30 days for the polo?” Screening is not anonymization. No raw chat is saved in business sessions, SQLite or application logs. The ADK session is discarded after the run.

Per instance: origin checks, 8 KB JSON, burst 30 and refill 120 HTTP requests/minute, 500 sessions with 30-minute idle expiry, one turn at a time per session and three inference workers. A separate inference bucket allows a burst of 10 runs and refills at 12/minute, with a three-second pause after failed generation or validation. It never gates presentation, reset or confirmation. LOW thinking, 512 output tokens per call, one transport attempt, 10-second transport timeout, 12-second async deadline and 14-second outer wait. Busy or unavailable turns return 429 or 503 without changing the request. Retry is manual and keeps the draft.

For live review, compare the random `turn_id` returned in the API with Cloud Run JSON logs. Repeat a question: expect distinct IDs. Each `model` event reports the provider/model, elapsed time, outcome, response number, native final flag and that response's input/output/thought tokens. The `final` summary sums usage across model responses; missing thoughts count as zero. Provider response IDs are included when exposed by ADK. Logs exclude messages, prompts, private identifiers and exception bodies.

**Local pilot only, before these refinements:** the reviewer observed mostly one response per turn, 1,085–1,098 input tokens, 38–77 candidate tokens, up to 136 thinking tokens and 2–6.8 seconds. These are not hosted performance guarantees or a spending cap. Allow for two billable calls per admitted turn when budgeting.
