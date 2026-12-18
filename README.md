# Returns Lab

Returns Lab is a fictional fashion boutique. Ask Lou about a return in French, English or Japanese, or try an illustrated suggestion. **Use synthetic examples only. Never enter personal information.** There is no real identity verification, payment, refund, shipment or support contact.

## Run locally

With Python 3.11+ and npm, run `npm ci`, `npm run build`, then `python server.py --offline`. Open the loopback address printed at startup. The bundle is generated, not committed. Run the offline acceptance cases with `python -m unittest discover -s tests`.

Try the forest green cotton piqué polo (`LAB-NORTH-7101`), the burgundy cardigan (`LAB-NORTH-7103`), or the eau de toilette and ecru sweater (`LAB-COAST-8201`). The short references `7101`, `7103` and `8201` also work. The fictional markets are not national policies.

Start with “Mon polo me serre aux épaules, combien de jours après la livraison pour vous le renvoyer ?”, then “Et le pull ?” and “Alors je le renvoie”. Try “The sweater swamps me” and “傷や破損はなく、付属品もすべて揃っています。” Switch the display language at any step. The current reply and controls translate; previous turns and the draft stay in the tab. Enter sends, Shift+Enter adds a line and composing text with an IME does not submit. Start over for a fresh conversation.

The fixed fixture date is 2026-10-12 UTC. NORTH allows 18 days and excludes chemical treatments; COAST allows 9 days and excludes fragrances. Delivery is day zero. The polo has 8 days left (through October 20), the cardigan closed October 11 and the sweater has 3 days left (through October 15). Items must be undamaged and complete, including accessories. Lou does not infer rules about tags, washing, shipping or exchanges.

`POST /api/chat` with `{"action":"chat","locale":"en","message":"How long do I have for the polo?"}`. Reuse the returned `session` for later turns. `example` takes a public order ID in `value`; `resume` returns from a side question; `present` translates without reinterpreting or issuing a quote. A reason is one of too small, too big or unsuitable color. An explicit condition statement or dedicated condition button leads to review. **Only the dedicated `confirm` action with the current token saves a demo return.** Assent in chat never confirms. The legacy `start` and direct API remain separate: direct lookup requires a matching fictional order number and `.example` email, and retains the old fixed reasons.

## Hosted preview

The container expects a built bundle and enables public-preview limits and Vertex intake. Supply `APP_HTTPS_ORIGIN` as the exact public HTTPS origin and `VERTEX_PROJECT` as the runtime project; use runtime Application Default Credentials with access to the configured model in Vertex EU. Never add credential files or environment exports to the repo or image.

`--vertex-intake` keeps the three [exact legacy inputs](factory/intake_fixtures.py) for `predict`. Separately, `interpret` can classify novel combinations of [approved vocabulary cues](factory/conversation_signals.py). For example, “My sweater sleeves swallow my hands” becomes `sleeve, cover, hand` with only the product enum, topic and locale. No raw chat, names, IDs, dates, customer details, stored reasons, history or action tokens are sent. Contact/identifier patterns and numbers suppress inference. Interpretation alone uses LOW thinking and a 384-token allowance including reasoning. Only a complete, single enumerated meaning is accepted. It can choose a grounded explanation or a clarifying question, never select a product, set a reason, attest, quote or commit. Answering the latest reason suggestion affirmatively selects that reason through the normal policy checks, not a condition or confirmation. Unknown meanings, errors, contention and exhausted budget use local rules. Technical details show the source used for the latest response, not the configured backend.

The public preview accepts JSON up to 8 KB, guards browser origins, allows a burst of 30 chat requests and refills at 120 per minute. Both model paths share six uncached attempts per process. Up to 500 chat sessions stay in memory with a 30-minute idle TTL. Rate, model and session state reset on restart. Each public conversation has a server-generated scope. Quotes expire after five minutes. An exact confirm retry within the same run replays the receipt. Scoped receipts expire 30 minutes after commit and are pruned opportunistically. SQLite is ephemeral and shared within an instance, and the legacy direct API retains instance-level uniqueness. Separate instances do not share this store. Production would require real authentication and durable shared storage.

The browser posts only the current turn, not the transcript. Free text is processed transiently by the server, not recorded in sessions, SQLite, model caches or application logs. Diagnostics contain codes and timing, not payloads. Hosting infrastructure may maintain separate logs.
