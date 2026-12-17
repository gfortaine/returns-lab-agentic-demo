# Returns Lab

Returns Lab is a fictional storefront prototype. **Never enter real data.** There is no OAuth or real identity verification: a public fixture order ID and matching `.example` email only unlock that demo order. No payment, refund, shipment, or support contact takes place.

## Run locally

With Python 3.11+ and npm, run `npm ci`, `npm run build`, then `python server.py --offline`. Open the loopback address printed at startup and follow the on-page guide. The bundle is generated, not committed. Run the offline acceptance cases with `python -m unittest discover -s tests -p test_showcase.py`.

At the reason step, type a predefined fictional phrase exactly as shown in the chat: `Does not fit my desk.` or `Too tall for the shelf` (English), `Cet article ne tient pas sur mon bureau.` (French), or `机に収まりません。` (Japanese). Free-text reasons are rejected without being echoed by the server or saved. Only predefined values are stored as reasons in SQLite.

The policy uses the fixed UTC fixture date of 2026-10-12. NORTH allows up to 18 days and excludes chemicals; COAST allows up to 9 days and excludes fragrances. Both count delivery as day zero. Language choice does not change policy. A separate confirmation after condition attestation saves a SQLite receipt; an exact retry in the same live session returns that receipt.

## Hosted preview

The container expects a built bundle and enables public-preview limits and Vertex intake. Supply `APP_HTTPS_ORIGIN` as the exact public HTTPS origin and `VERTEX_PROJECT` as the runtime project; use Google Application Default Credentials (ADC) with access to Gemini 3.8 Flash in Vertex EU. Never add credential files or environment exports to the repo or image. Only the three fixed synthetic phrases in [the allowlist](factory/intake_fixtures.py) can reach Vertex; order details, contact fields and return reasons cannot. Eligibility and confirmation never depend on the model.

The public preview accepts JSON up to 8 KB, guards browser origins, allows a burst of 30 chat requests and refills at 120 per minute. Vertex allows six uncached attempts per process. Up to 500 chat sessions stay in memory with a 30-minute idle TTL. Rate, model and session state reset on restart. SQLite is shared within an instance and disposable; a previous visitor may already have returned an item. Separate instances do not share this store. Production would require real authentication and durable shared storage.
