---
name: Resolve
description: A transaction tape for reconstructing order evidence.
colors:
  navy: "#172943"
  blue: "#234fa0"
  blue-deep: "#1c3d76"
  focus: "#3469be"
  selection: "#e4ecfb"
  rust: "#a33b17"
  orange: "#ff9a6d"
  brand-rust: "#bc5028"
  flagged-row: "#fff1e9"
  paper: "#ffffff"
  line: "#d6dce4"
  muted: "#536071"
  rail: "#f3f5f8"
typography:
  headline:
    fontFamily: "Georgia, serif"
    fontSize: "clamp(31px, 3.3vw, 50px)"
    fontWeight: 400
    lineHeight: 1.1
    letterSpacing: "-.033em"
  body:
    fontFamily: '"Inter Variable", Inter, system-ui, sans-serif'
    fontSize: "12px"
    lineHeight: 1.5
  record:
    fontFamily: 'ui-monospace, "Cascadia Mono", "SFMono-Regular", Consolas, monospace'
    fontSize: "11px"
rounded:
  action: "2px"
  dialog: "3px"
  field: "6px"
spacing:
  page-gutter: "4vw"
  inline: "8px"
  control: "12px"
components:
  case-masthead:
    backgroundColor: "{colors.navy}"
    textColor: "{colors.paper}"
    padding: "25px 4vw"
  button-primary:
    backgroundColor: "{colors.blue}"
    textColor: "{colors.paper}"
    rounded: "{rounded.action}"
    height: "40px"
    padding: "6px 12px"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.navy}"
    rounded: "{rounded.action}"
    height: "40px"
    padding: "6px 12px"
  search-field:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.navy}"
    rounded: "{rounded.field}"
    width: "230px"
    padding: "4px 6px 4px 11px"
  case-tab-active:
    textColor: "{colors.blue-deep}"
    height: "43px"
  flagged-event:
    backgroundColor: "{colors.flagged-row}"
    textColor: "{colors.navy}"
    height: "59px"
  decision-rail:
    backgroundColor: "{colors.rail}"
    textColor: "{colors.navy}"
---

# Design System: Resolve

## Overview

**Creative North Star: "The Transaction Tape"**

Resolve reconstructs an order across four sources on a shared UTC chronology. A horizontal triage strip leads to a navy case masthead, a white ruled reconstruction, and a separate decision rail.

**Key Characteristics**

- The masthead pairs case identity and status with the reconciled totals.
- Four desktop source tracks make events easy to compare against a shared time axis.
- Rust orange marks excess payment and the record that explains it.

## Colors

### Primary

Ink navy frames the case, and blue marks navigation and controls. White provides contrast across the masthead and a quiet background for reconstruction.

### Secondary

Rust draws attention to excess payment, the corresponding transaction, and confirmed findings on light surfaces. Light orange brings excess into focus against the navy masthead. Labels identify the source, certainty, and case status alongside each accent.

### Neutral

Use muted slate for timestamps and supporting details. Cool rules separate time, source tracks, and decisions.

## Typography

Georgia carries the case masthead and reconstruction headings. Inter Variable carries controls, labels, and prose. Use tabular monospace for order IDs, record IDs, UTC timestamps, amounts, and raw source records.

## Layout

The triage strip places search and filters above a horizontally scrollable queue. The masthead brings the buyer, order details, status, and balances together. The reconstruction uses a shared time column with numbered tracks for Orders, Payments, Inventory, and Shipping. Findings and resolution have their own rail alongside the reconstruction on desktop.

At 940px and below, findings follow the evidence and cases with findings gain a jump link in the masthead. At 700px and below, search spans the triage strip and a single timeline carries events in UTC order with adjacent source names and record controls.

## Elevation & Depth

Rules, tonal surfaces, and the dark masthead establish the hierarchy. The confirmation dialog separates from the case with a dark translucent backdrop.

## Shapes

The Resolve mark is two offset diagonal strokes. Use square rules to align evidence and compact corners for controls.

## Components

### Triage strip

Search and filter investigations, and show the current selection in the horizontal results. Case selection updates the URL and takes focus to the case heading once its evidence loads.

### Reconstruction

Timeline, Source records, and Audit trail share the case evidence tabs. A record control opens and focuses the exact source record. The payload unfolds briefly when motion is enabled. Keep events in UTC order with the source and amount adjacent to the event.

### Decision rail

Present the finding’s certainty, supporting records, and proposed action together. Approve and Reject open a confirmation that identifies the action and asks for a reviewer and reason. Audit entries show the outcome, rationale, evidence snapshot, and simulated receipt when available. Healthy cases end with a reconciliation summary.

## Do's and Don'ts

- **Do** keep source labels and exact record links visible as the reconstruction adapts.
- **Do** carry the amount and target into the review confirmation and the outcome into the audit trail.
- **Don't** rely on color alone to identify a status, source, or finding.
