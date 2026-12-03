# Refund reliability and concurrency

## How the workflow works

An investigation matches order, payment, checkout and tracking identifiers. It reconciles completed captures and linked refunds in integer cents. Conflicting evidence can produce a finding without an executable action. Sorting events by normalized UTC time reconstructs the sequence even when records arrive out of order.

Before changing a case, Resolve takes a PostgreSQL SHARE ROW EXCLUSIVE lock on the source table, then locks the parent order. PostgreSQL takes a conflicting table lock before direct source writes reach a child row. Previously an update could hold the payment row while its trigger waited for the order, and a refresh holding that order could wait for the payment row. The regression test observes the competing write waiting and verifies that its change survives the refresh.

The lock is coarse. Investigations using the order lock, including provider reads, serialize across orders. Ordinary snapshot reads can proceed. The in-memory benchmark excludes database contention and network latency.

An authenticated approval commits its evidence and request key before dispatch. The provider can succeed even if the next local write fails. Recovery first searches the provider for the receipt and compares the request key, charge, amount and currency. An eligible retry reuses the original key. Expired or conflicting outcomes reserve the order for investigation. An operator can record notes and check Stripe evidence. Only verified provider evidence can resolve the outcome.

## Controlled failure evaluation

The PostgreSQL workflow tests keep the test provider's records outside the database transaction. Each test starts in a fresh schema. Keys count external requests, and the provider ledger and local audit are checked separately.

| Injected condition | Observable check |
| --- | --- |
| Four concurrent approvals | One matching receipt, one approval and one provider submission |
| Duplicate and older signed webhook deliveries | One row per distinct event ID. Refresh rereads the provider and preserves the verified outcome |
| Timeout before provider success | Retry uses the original key. Subsequent reconciliation returns the recorded result |
| Lost response after provider success | Reconciliation discovers the matching receipt without another refund |
| Local interruption after provider success | The approval survives rollback and recovery finds the provider receipt |
| Changed source evidence during approval | The reviewer sees a stale-proposal conflict and the database contains no approval |
| Expired key or conflicting receipt | The operator can investigate and record a check. A replacement refund remains blocked |
| Provider reports a later failure | Refresh updates the audit outcome and reconciled balance |

These are deterministic examples of the specified faults. They establish behavior for those interleavings and provider responses. They do not estimate an incident rate in production.

Run the suite with a separate Compose project and database volume:

~~~sh
docker compose -p resolve-reliability run --build --rm -T test
~~~
