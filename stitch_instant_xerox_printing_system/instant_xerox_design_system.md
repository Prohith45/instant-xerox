---
name: "Instant Xerox"
description: "High-contrast, crisp light-mode design system for Instant Xerox, a zero-login college library self-service printing system."
---

## Overview

Instant Xerox is built for speed, zero-friction legibility, and unmistakable state clarity under bright library lighting and on mobile screens in a hurry. The visual language is **High-Contrast Utilitarian Modernism**: a crisp white and cool-slate canvas anchored by deep navy typography, electric blue primary actions, emerald green verified states, and bold red error signals. Every element serves a single immediate task—uploading a PDF, paying via UPI, entering a 4-digit Release PIN at a 1080p kiosk, or verifying a print queue at the attendant counter.

## Colors

The palette preserves the four core brand and semantic colors verbatim while pairing them with tonal surface and container neutrals for accessible contrast across mobile, kiosk, and dashboard viewports.

- **Deep Navy (`deep-navy`, `#0F172A`):** Primary ink, kiosk headings, and dark-navy secondary actions (`Approve & Print`).
- **Electric Blue (`electric-blue`, `#2563EB`):** Primary interactive actions (`Proceed to Pay`, `Open UPI App & Pay`, `PRINT NOW`).
- **Emerald Green (`emerald-green`, `#16A34A`):** Verified payment state, Release PIN card, `PAID` status, and `Approve & Unlock PIN` action.
- **Bold Red (`bold-red`, `#DC2626`):** Error states, invalid/used PIN alerts, and destructive clear actions.

```yaml
colors:
  deep-navy: "#0F172A"
  electric-blue: "#2563EB"
  emerald-green: "#16A34A"
  bold-red: "#DC2626"
  primary: "#2563EB"
  on-primary: "#FFFFFF"
  primary-container: "#DBE1FF"
  on-primary-container: "#00174B"
  secondary: "#0F172A"
  on-secondary: "#FFFFFF"
  secondary-container: "#E1E2ED"
  on-secondary-container: "#131B2E"
  success: "#16A34A"
  on-success: "#002109"
  success-container: "#C5FFC8"
  on-success-container: "#002109"
  error: "#DC2626"
  on-error: "#FFFFFF"
  error-container: "#FFDAD6"
  on-error-container: "#410002"
  warning: "#D97706"
  on-warning: "#2A2A2A"
  warning-container: "#FEF3C7"
  on-warning-container: "#451A03"
  surface: "#F8FAFC"
  surface-container-lowest: "#FFFFFF"
  surface-container-low: "#F1F5F9"
  surface-container: "#E2E8F0"
  surface-container-high: "#CBD5E1"
  on-surface: "#0F172A"
  on-surface-variant: "#475569"
  outline: "#64748B"
  outline-variant: "#CBD5E1"
```

## Typography

A three-role Google Fonts system optimized for rapid scanning at arm's length (kiosk) and on-the-go mobile screens: **Wix Madefor Display** for crisp geometric headings, **Instrument Sans** for clean Neo-Grotesque UI labels and body copy, and **Spline Sans Mono** for 4-digit Release PINs, Job Codes, UTR inputs, and `tabular-nums` currency amounts.

```yaml
typography:
  display-xl:
    fontFamily: "Spline Sans Mono"
    fontSize: 56px
    fontWeight: 700
    lineHeight: 64px
    letterSpacing: 4px
  display-xl-mobile:
    fontFamily: "Spline Sans Mono"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 40px
    letterSpacing: 3px
  display-lg:
    fontFamily: "Wix Madefor Display"
    fontSize: 40px
    fontWeight: 700
    lineHeight: 48px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Wix Madefor Display"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Wix Madefor Display"
    fontSize: 28px
    fontWeight: 700
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-md:
    fontFamily: "Wix Madefor Display"
    fontSize: 22px
    fontWeight: 700
    lineHeight: 28px
    letterSpacing: -0.15px
  title-lg:
    fontFamily: "Instrument Sans"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: 0px
  title-md:
    fontFamily: "Instrument Sans"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Instrument Sans"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Instrument Sans"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Instrument Sans"
    fontSize: 13px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Instrument Sans"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.25px
  mono-lg:
    fontFamily: "Spline Sans Mono"
    fontSize: 24px
    fontWeight: 700
    lineHeight: 30px
    letterSpacing: 1px
  mono-md:
    fontFamily: "Spline Sans Mono"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0.25px
  mono-sm:
    fontFamily: "Spline Sans Mono"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.25px
```

## Layout & Spacing

Mobile screens use a single-column fluid container (`max-w-md` centered) with `16px` horizontal padding and `16px`–`24px` vertical card gaps. Desktop screens (1080p Kiosk and Admin Dashboard) use a 12-column CSS Grid with `24px` gutters and generous `32px` outer margins. All spacing follows a strict `4px` base grid.

```yaml
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  3xl: 48px
```

## Elevation & Depth

Surface hierarchy relies on crisp tonal contrast (`surface` `#F8FAFC` base canvas with `surface-container-lowest` `#FFFFFF` elevated cards) paired with 1px `outline-variant` (`#CBD5E1`) borders and subtle ambient shadows (`0 1px 3px rgba(15, 23, 42, 0.06)`). No heavy drop shadows, no glassmorphism, and no decorative gradients.

## Shapes

Clean, confident corners with tactile clarity: `8px` for inputs, segmented controls, and compact action buttons; `12px` for primary CTA buttons and keypad keys; `16px` for cards and panels; and `9999px` for status pills and badges.

```yaml
rounded:
  sm: 6px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  xl: 20px
  full: 9999px
```

## Motion & Micro-interaction

Interactions feel immediate and mechanical—tactile button presses and crisp state transitions without bounce or decorative loops.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

Copy is direct, instructional, and zero-jargon. Buttons use clear verb-first labels (`Proceed to Pay`, `Open UPI App & Pay`, `PRINT NOW`, `Approve & Unlock PIN`). Statuses use unambiguous uppercase badges (`WAITING`, `PAID`, `PRINTED`). Currency always uses the `₹` symbol with `tabular-nums`, and job codes use `#` prefix (`#4821`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
