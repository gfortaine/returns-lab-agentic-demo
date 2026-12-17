# Returns Lab

Returns Lab is a fictional storefront prototype. **Never enter real data.** There is no OAuth or real identity verification: a public fixture order ID and matching `.example` email only unlock that demo order. No payment, refund, shipment, or support contact takes place.

## Run locally

With Python 3.11+ and npm, run `npm ci`, `npm run build`, then `python server.py --offline`. Open the loopback address printed at startup. The bundle is generated, not committed. Run the offline acceptance cases with `python -m unittest discover -s tests`.

Choose the eligible linen lamp (`LAB-NORTH-7101`), the expired pencil tray (`LAB-NORTH-7103`), or the order with an excluded diffuser (`LAB-COAST-8201`). The guide looks up the selected public fixture without asking for an email. Choose an item and a fixed reason, attest to its condition, then review and explicitly confirm for a demo receipt. French is the default; English and Japanese can be selected at any step without restarting or confirming.

The policy uses the fixed UTC fixture date of 2026-10-12. NORTH allows up to 18 days and excludes chemicals; COAST allows up to 9 days and excludes fragrances. Both count delivery as day zero. The existing `/api/chat` integration still accepts fixture lookup and predefined reasons; arbitrary reasons are not echoed or saved. The guided `start` action opens one of the three public fixtures, and `present` translates the current stage without reissuing a confirmation or saving a return. An exact confirmation retry in the same live session returns the same SQLite receipt.

## Hosted preview

The container expects a built bundle and enables public-preview limits and Vertex intake. Supply `APP_HTTPS_ORIGIN` as the exact public HTTPS origin and `VERTEX_PROJECT` as the runtime project; use Google Application Default Credentials (ADC) with access to Gemini 3.8 Flash in Vertex EU. Never add credential files or environment exports to the repo or image. Only the three fixed synthetic phrases in [the allowlist](factory/intake_fixtures.py) can reach Vertex; order details, contact fields and return reasons cannot. Eligibility and confirmation never depend on the model.

The public preview accepts JSON up to 8 KB, guards browser origins, allows a burst of 30 chat requests and refills at 120 per minute. Vertex allows six uncached attempts per process. Up to 500 chat sessions stay in memory with a 30-minute idle TTL. Rate, model and session state reset on restart. The server generates a distinct, expiring scope for each guided run, so different visitors can rehearse the same fixture without interfering with one another. An exact retry of a confirm request within the same run still replays the receipt. Scoped receipts expire 30 minutes after commit and are pruned opportunistically. SQLite is ephemeral and shared within an instance, and the legacy direct API retains instance-level uniqueness. Separate instances do not share this store. Production would require real authentication and durable shared storage.

Application request logs contain stage, locale, intake source and timing, not payloads. Hosting infrastructure may maintain separate logs.
