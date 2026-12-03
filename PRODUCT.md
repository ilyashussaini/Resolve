# Resolve product brief

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Python, FastAPI, PostgreSQL, React, TypeScript, and Docker Compose.

## Users and purpose

Support and operations reviewers look up an order, establish what happened across disconnected systems, and decide what to do next. The portfolio demonstration should let a reviewer trace every finding back to source records and see exactly what an approval changes.

## Workspace direction

The transaction tape puts order triage first and aligns Orders, Payments, Inventory, and Shipping to one UTC chronology. A separate decision rail keeps the finding, supporting records, and proposed action visible together. On phones, one chronological track keeps source names beside their events, followed by findings and resolution with a jump from the case header.

The editorial statement dossier emphasized the case narrative. The source comparison board gave each system a parallel column. The transaction tape was selected because timing across systems is central to reconciling an order.

## Scope and acceptance

- Seed a duplicate charge, a paid order missing fulfillment, conflicting shipment statuses, and two healthy orders.
- Query independent synthetic records for orders, payments, inventory, and shipping. Correlate by exact identifiers and sort timestamped evidence in UTC.
- Show confirmed discrepancies separately from uncertain evidence. Reconcile money in integer cents and account for payment and refund statuses.
- Authenticate the reviewer before accepting a decision. Simulated refunds commit with their audit. Stripe test refunds require a durable human approval, a fresh provider check, and a reconciled receipt. Show pending outcomes and offer refresh when the evidence changes. Fulfillment and delivery proposals record manual follow-up.
- Verify the seed scenarios, negative controls, and review through automated backend and browser checks against PostgreSQL.
