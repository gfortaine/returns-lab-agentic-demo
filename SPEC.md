# Feature: Returns Lab

All records, goods and market rules are fictional. The feature ends at a saved demo receipt.

| Story | Independent acceptance case | Verification |
| --- | --- | --- |
| RL-01 — As a visitor, I can review a return before deciding. | Given the lamp order and a fresh store, selecting the item and attesting leaves zero returns. Typing assent is not confirmation. Explicit confirmation saves one return; retrying the same token returns the same receipt and leaves one row. | `test_attest_confirm_and_retry` |
| RL-02 — As a visitor, I cannot see an order with a nonmatching email. | Given a known order ID and a random `.example` email, the refusal is identical to an unknown order's and includes no item choices or receipt. | `test_wrong_email_discloses_nothing` |
| RL-03 — As a visitor, I get predictable fictional eligibility. | NORTH accepts day 18 but not day 19 and excludes chemicals. COAST accepts day 9 but not day 10 and excludes fragrances without blocking a qualifying sibling item. An undelivered order is ineligible. | `test_market_eligibility` |
| RL-04 — As a visitor, I can stop safely. | Given a reviewed request, cancel, then send its old confirmation token; the return count remains zero. Refusing condition attestation also creates nothing. | `test_non_confirming_paths_do_not_write` |
| RL-05 — As an operator, I limit hosted inference and chat traffic. | Chat keeps contacts and reasons out of model intake. A fake Vertex transport receives only exact canonical phrases, reuses successes, and stops after six uncached attempts across adapters. The chat guard rejects wrong or duplicate origins and oversized requests, and applies the configured burst and refill. | `test_chat_keeps_contacts_and_reason_out_of_intake`, `test_vertex_allowlist_and_budget`, `test_public_chat_guards` |
| RL-06 — As a new visitor, I can complete the guide in a browser. | In real Chromium with a fresh store, open the page and check the warning and `noindex, nofollow`. Follow the guide using the exact English phrase and listed order, select the lamp, and enter `Does not fit my desk.`. Check that attestation opens review without a receipt and that explicit confirmation displays a receipt. | Chromium scenario, pending orchestrator run |
