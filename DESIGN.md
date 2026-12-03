---
name: Resolve
description: An evidence ledger for order investigations.
colors:
  green: "#225844"
  green-dark: "#174434"
  mint: "#deeee3"
  amber: "#794810"
  amber-paper: "#f8ecda"
  blue: "#2f5365"
  blue-paper: "#e9f0f4"
  ink: "#1b2822"
  muted: "#52615a"
  line: "#dce3dc"
  paper: "#fdfdfb"
  sidebar: "#f1f4ef"
  app-bar: "#14271f"
  review-panel: "#f7f9f5"
  search-field: "#fbfcf9"
  white: "#fff"
typography:
  headline:
    fontFamily: '"Inter Variable", Inter, system-ui, sans-serif'
    fontSize: "clamp(33px, 3.5vw, 51px)"
    fontWeight: 690
    lineHeight: 1
    letterSpacing: "-.04em"
  title:
    fontFamily: '"Inter Variable", Inter, system-ui, sans-serif'
    fontSize: "21px"
    fontWeight: 680
    lineHeight: 1.25
    letterSpacing: "-.033em"
  body:
    fontFamily: '"Inter Variable", Inter, system-ui, sans-serif'
    fontSize: "12px"
    lineHeight: 1.5
  label:
    fontFamily: '"Inter Variable", Inter, system-ui, sans-serif'
    fontSize: "11px"
    fontWeight: 650
  record:
    fontFamily: 'ui-monospace, "Cascadia Mono", "SFMono-Regular", Consolas, monospace'
    fontSize: "11px"
rounded:
  counter: "4px"
  control: "5px"
  panel: "6px"
  dialog: "12px"
spacing:
  counter: "4px"
  inline: "8px"
  row: "12px"
  section: "15px"
components:
  button-primary:
    backgroundColor: "{colors.green}"
    textColor: "{colors.white}"
    rounded: "{rounded.control}"
    padding: "6px 12px"
  button-primary-hover:
    backgroundColor: "{colors.green-dark}"
  button-secondary:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "6px 12px"
  search-field:
    backgroundColor: "{colors.search-field}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "4px 6px 4px 11px"
  case-tab-active:
    textColor: "{colors.green-dark}"
    height: "43px"
  status-badge:
    backgroundColor: "{colors.mint}"
    textColor: "{colors.green}"
    typography: "{typography.label}"
    rounded: "{rounded.control}"
    padding: "5px 8px"
  finding-card:
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "13px 12px"
---

# Design System: Resolve

## Overview

**Creative North Star: "The Evidence Ledger"**

Resolve gives the chronology the widest column and keeps decisions within reach. A dark application bar marks the simulation boundary above a pale queue, a warm-white case sheet, and a lightly tinted review panel. Fine rules keep records aligned and easy to scan.

**Key Characteristics**

- Ruled evidence rows keep time, source, event, amount, and record access aligned.
- Text labels identify status and certainty alongside color.
- Review controls stay close to the evidence they act on.

## Colors

### Primary

Forest green marks approval, selected tabs, and evidence links. Deep green is used on hover and for standalone evidence links. Mint supports positive statuses and action icons.

### Secondary

Amber identifies confirmed discrepancies and flagged payments. Its pale background locates the affected row or finding.

### Tertiary

Slate blue and its pale companion identify uncertain evidence.

### Neutral

Near-black green is the reading ink, and muted green-gray carries metadata and supporting detail. Paper, queue, and review surfaces use closely related tints. The dark application bar carries the product name and Simulation label.

## Typography

Inter Variable carries the hierarchy, from the large case heading to compact labels. Regular prose sits below the section headings. Use tabular monospace for order and record IDs, UTC event times, monetary values, and raw payloads.

## Layout

The desktop queue is 285px wide. The case header pairs the buyer and status with the reconciled totals. Below the tabs, evidence takes the flexible column and the findings panel gets 32% of the case grid with a 291px minimum.

At 1130px and below, the queue narrows to 240px, the review column to 273px, and the case header can wrap. At 940px and below, findings and resolution follow the evidence in one column. Cases with findings display a jump link in the case header. At 700px and below, the queue stacks above the case, the totals span the case width, and compact timeline rows keep timestamps and record actions visible.

## Elevation & Depth

Surface tints and one-pixel rules establish depth. Inset edges pick out the selected queue item and flagged timeline event. The confirmation dialog uses a translucent dark backdrop to separate it from the case.

## Shapes

Controls and compact status labels have small corners. Search, totals, and finding cards use slightly softer corners, while queue rows and tabs stay square against their rules. The confirmation dialog uses a larger radius.

## Components

### Queue and search

Search filters by order, customer, item, and summary. Submitting an exact order ID or a single match opens the case. The selected row has a tinted background and leading inset edge. Case selection updates the URL and moves focus to the case heading when the evidence loads.

### Evidence navigation

Timeline, Source records, and Audit trail share an underlined selected tab and support arrow keys, Home, and End. Timeline entries group by UTC date, align their amounts, and expose a named record control. Opening a supporting record switches to Source records, expands and focuses the matching record, and brings it into view.

### Findings and review

Certainty labels and icons distinguish confirmed findings from uncertain evidence. A healthy case explains that the records reconcile. The approval button is filled and the rejection button is outlined. Either opens a confirmation that identifies the action and asks for the reviewer and reason. Audit entries show the outcome, reason, evidence snapshot, and simulated execution receipt when one exists.

## Do's and Don'ts

- **Do** Keep the exact source record reachable from each timeline event and finding.
- **Do** Keep keyboard focus visible, and give loading, empty, and error states readable text.
- **Don't** Use color alone to communicate case status or certainty.
