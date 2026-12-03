# Resolve product brief

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Python, FastAPI, PostgreSQL, React, TypeScript, and Docker Compose.

## Users and purpose

Support and operations reviewers look up an order, establish what happened across disconnected systems, and decide what to do next. The portfolio demonstration should let a reviewer trace every finding back to source records and see exactly what an approval changes.

## Scope and acceptance

- Seed a duplicate charge, a paid order missing fulfillment, conflicting shipment statuses, and two healthy orders.
- Query independent synthetic records for orders, payments, inventory, and shipping. Correlate by exact identifiers and sort timestamped evidence in UTC.
- Show confirmed discrepancies separately from uncertain evidence. Reconcile money in integer cents and account for payment and refund statuses.
- Let a reviewer approve or reject an evidence-backed proposal. Execute only a simulated duplicate-charge refund. Persist the decision, evidence references, and execution receipt together. The other two proposals record a manual follow-up.
- Verify the seed scenarios, negative controls, and review through automated backend and browser checks against PostgreSQL.
