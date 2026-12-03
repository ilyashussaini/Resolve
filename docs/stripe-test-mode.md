# Run the Stripe sandbox demonstration

Use a dedicated Stripe sandbox. Resolve accepts a server-side test secret starting with `sk_test_`. The application uses the official Python SDK and its default Stripe API endpoint. The browser receives payment evidence with an allowlist of fields. The simulated order, inventory and shipping systems continue to run locally.

## Configure the local environment

1. In the Stripe Dashboard, switch to your sandbox, open **Developers → API keys**, and obtain its test secret key. Use the same sandbox in the Stripe CLI. [Stripe API keys](https://docs.stripe.com/keys)
2. To test signed deliveries, open a separate local terminal and run the following commands. Leave the listener running and keep its signing secret in that terminal. Use the listener's current secret when prompted below. [Stripe CLI](https://docs.stripe.com/stripe-cli/use-cli)

   ```sh
   stripe login
   stripe listen --events payment_intent.succeeded,charge.succeeded,charge.updated,charge.refunded,refund.created,refund.updated,refund.failed --forward-to http://127.0.0.1:8000/api/stripe/webhook
   ```

3. From the repository root, use PowerShell's masked prompts. Choose a private ASCII reviewer password. These commands put the values in the current process environment and pass them only to the app container at runtime. The webhook variable can be omitted when using manual reconciliation alone.

   ```powershell
   function Read-ResolveSecret([string]$prompt) {
       $secret = Read-Host $prompt -AsSecureString
       ([System.Net.NetworkCredential]::new('', $secret)).Password
   }
   $env:RESOLVE_REVIEWER = 'reviewer'
   $env:RESOLVE_REVIEWER_PASSWORD = Read-ResolveSecret 'Local reviewer password'
   $env:STRIPE_SECRET_KEY = Read-ResolveSecret 'Stripe sandbox secret key'
   $env:STRIPE_WEBHOOK_SECRET = Read-ResolveSecret 'Stripe CLI webhook signing secret'
   docker compose up -d --build --wait
   ```

   On Bash, `read -rsp 'Stripe sandbox secret key: ' STRIPE_SECRET_KEY; echo` reads a masked value. Repeat for `STRIPE_WEBHOOK_SECRET` and `RESOLVE_REVIEWER_PASSWORD`, then run `export STRIPE_SECRET_KEY STRIPE_WEBHOOK_SECRET RESOLVE_REVIEWER_PASSWORD RESOLVE_REVIEWER=reviewer` before starting Compose.

   Keep these terminals private. Docker administrators can inspect container environments. Avoid sharing Compose configuration dumps, CLI output, HAR files or browser traces.

## Investigate and approve

1. Run `docker compose exec app python -m resolve.stripe_demo ORD-20001`. It creates two $129.00 USD sandbox PaymentIntents for one synthetic checkout. Resolve saves both intent IDs before confirming either with Stripe's test payment method. Rerun the same order ID after interruption to resume. Use a fresh order ID for a new demonstration.
2. Open [the case](http://127.0.0.1:8000/?order=ORD-20001). Expect $258.00 collected against a $129.00 order. Inspect both charges. They must have distinct PaymentIntents, the same order and checkout metadata, and distinct provider posting times. Missing capture evidence keeps the finding uncertain. Refresh after Stripe makes a delayed balance transaction available.
3. Select **Approve**. Verify the charge ID, USD amount and test environment. Enter your configured reviewer credentials and a reason, then confirm. Rejection records a decision without issuing a refund.
4. The audit records the authenticated reviewer, approved evidence and eventual Stripe refund ID. Verify the same `re_` receipt, charge and amount in the sandbox Dashboard. A confirmed refund brings net collected back to $129.00. For a pending request, use **Reconcile refund**. A signed webhook or reopening the case can also observe a receipt without issuing a request.
5. If the evidence changed, use **Refresh case evidence** and review the current proposal. If the full provider read is unavailable, retry when Stripe is reachable. The previously committed approval survives the outage.

## What recovery guarantees

- The order lock coordinates local evidence changes with review. A full provider read checks the registered intents, charge identities, exact metadata, currencies and refund balances before creating an approval. The gateway checks the specific charge again immediately before submission. Independent actors can still change Stripe state between provider reads.
- PostgreSQL commits the human decision and a random idempotency key before the external write. A connection failure leaves the audit pending. A retry under the same order lock searches the provider refunds, checks the original evidence, then reuses the same key when eligible. A key match alone cannot confirm the outcome. Charge, amount, currency and receipt evidence must agree.
- The retry window closes 23 hours after approval. After that, reconciliation can observe a matching receipt, but cannot submit a new refund. For expired or conflicting outcomes, choose **Check provider evidence**, enter your investigation notes and authenticate. Resolve records the check and keeps the refund reserved until the provider evidence supports a definite outcome. [Stripe idempotency](https://docs.stripe.com/api/idempotent_requests)
- Verified webhook event IDs are deduplicated in the same transaction as evidence refresh. Each delivery rereads authoritative objects. Old events cannot roll a newer outcome backward. A refresh failure rolls back the event ID so Stripe can redeliver. Webhooks have no authority to approve or submit refunds. [Stripe webhooks](https://docs.stripe.com/webhooks)
- This demo models registered, single-currency, immediately captured card payments. It uses the related charge balance transaction's creation time as evidence of posting. Ties, absent posting evidence, different checkout obligations and disputed charges do not qualify for an executable duplicate refund. The seed command registers the complete set of intents for the demo checkout. Unregistered payments elsewhere in the Stripe account are outside the investigation.

To return to the credential-free demo, stop the listener, clear the four variables in your shell and run `docker compose up -d --force-recreate app`. Previously registered Stripe cases need the same sandbox credentials to refresh.

## Native Stripe acceptance record

On December 2, 2026 (Pacific time), the reviewer approved the duplicate payment on synthetic order `ORD-20001` in Microsoft Edge. Resolve and the Stripe sandbox API agreed on the outcome.

| Evidence | Verified result |
| --- | --- |
| Captures | Two successful test-mode charges of $129.00 USD each |
| Original charge | `ch_3UiRIi4G2Nn2Zqmw0HzvCPXu` succeeded and remains unrefunded |
| Refunded charge | `ch_3UiRIi4G2Nn2Zqmw1B5kY0nE` on `pi_3UiRIi4G2Nn2Zqmw1NwqNBR0` |
| Stripe receipt | `re_3UiRIi4G2Nn2Zqmw1x4XMBY0` succeeded for 12,900 USD cents |
| Resolve audit | One approval by `reviewer` for proposal `5339064eca84b7ce5a3cfa7e` at 2026-12-03 04:21:08 UTC, with three evidence records and outcome `stripe_refunded` |
| Reconciled totals | $258.00 captured, $129.00 refunded, $129.00 net collected, $0.00 excess |

The Codex in-app browser returned HTTP 401 for the approval. Microsoft Edge worked with the same credentials, as reported by the reviewer. The underlying browser issue remains unconfirmed.

Stripe CLI 1.55.17 forwarded a signed sandbox `payment_intent.created` event, `evt_3UiRZR4G2Nn2Zqmw0Nv7rFNk`, for a separate unconfirmed intent. A temporary loopback app instance used the listener's signing secret and the existing database. The original delivery and an immediate replay of the same body and signature both returned HTTP 200. The webhook table contained one row for the event after each delivery. The probe intent received zero funds and was canceled. This verified native signature acceptance and event deduplication. The registered-order refund webhook path is covered by the PostgreSQL regression suite.
