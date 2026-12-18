# Returns Lab

Returns Lab is a fictional fashion boutique. Its virtual assistant guides a return using illustrated items and quick replies. **No personal data is needed.** There is no real identity verification, payment, refund, shipment or support contact.

## Run locally

With Python 3.11+ and npm, run `npm ci`, `npm run build`, then `python server.py --offline`. Open the loopback address printed at startup. The bundle is generated, not committed. Run the offline acceptance cases with `python -m unittest discover -s tests`.

Try the forest green cotton piqué polo (`LAB-NORTH-7101`), the burgundy cardigan outside its return window (`LAB-NORTH-7103`), or the eau de toilette and ecru sweater (`LAB-COAST-8201`). Only the sweater is eligible in that last order. France and Japan describe fictional examples, not national return policies.

Before choosing an order, expand the return conditions for a local explanation of the examples. This does not start a session. Select an item, choose a reason (too small, too big or unsuitable color), then check its condition. Only explicit confirmation after review creates a demo receipt. French is the default. Switch to English or Japanese at any step without restarting or confirming.

The fixed fixture date is 2026-10-12 UTC. NORTH allows 18 days and excludes chemicals; COAST allows 9 days and excludes fragrances. Delivery is day zero. On `/api/chat`, `start` opens a public example without asking for an email. `present` translates the current view, including the verified item variants and reason, without issuing a new confirmation or saving a return. Direct fixture lookup still requires a matching fictional order number and `.example` email. Legacy fixed reasons retain their meanings but are not offered in the guide. Arbitrary reasons are not echoed or saved.

## Hosted preview

The container expects a built bundle and enables public-preview limits and Vertex intake. Supply `APP_HTTPS_ORIGIN` as the exact public HTTPS origin and `VERTEX_PROJECT` as the runtime project; use Google Application Default Credentials (ADC) with access to Gemini 3.8 Flash in Vertex EU. Never add credential files or environment exports to the repo or image. Only exact matches for the three synthetic clothing-return phrases in [the allowlist](factory/intake_fixtures.py) can reach Vertex; order details, contact fields and return reasons cannot. Eligibility and confirmation never depend on the model.

The public preview accepts JSON up to 8 KB, guards browser origins, allows a burst of 30 chat requests and refills at 120 per minute. Vertex allows six uncached attempts per process. Up to 500 chat sessions stay in memory with a 30-minute idle TTL. Rate, model and session state reset on restart. The server generates a distinct, expiring scope for each guided run, so different visitors can rehearse the same fixture without interfering with one another. An exact retry of a confirm request within the same run still replays the receipt. Scoped receipts expire 30 minutes after commit and are pruned opportunistically. SQLite is ephemeral and shared within an instance, and the legacy direct API retains instance-level uniqueness. Separate instances do not share this store. Production would require real authentication and durable shared storage.

Application request logs contain stage, locale, intake source and timing, not payloads. Hosting infrastructure may maintain separate logs.
