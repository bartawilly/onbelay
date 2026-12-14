---
name: design-gate
description: "Gate for changes users can see: load design skills first, compare against the target, then walk keyboard, small screens and loading, error and empty states. Use when a change alters what users see."
---

# Design gate

A UI change is done when a person could use it, not when its tests pass. Bot approval never clears this gate.

## Before building

1. Load a design companion if one is installed (`companions.json`, role `design`). If none is, use this checklist alone.
2. Name the visual target: a mockup, a screenshot of the current screen, or the nearest existing screen to match.
3. Reuse the project's components and tokens before adding new ones.

## The walk

Run it in a browser, on the PR's own preview when one exists, at the final head. Tick each box or write why it does not apply.

- [ ] Side by side with the target: spacing, type, colour and alignment match, or the difference is intended and stated.
- [ ] Keyboard only: every control is reachable in a sensible order, and focus is always visible.
- [ ] Screen reader basics: controls have names, images have alt text, headings are in order.
- [ ] A narrow phone width (about 360 px) and a wide desktop: nothing overflows, overlaps or hides.
- [ ] Loading, error and empty states each render, and say what to do next.
- [ ] Long text, long names and large numbers do not break the layout.
- [ ] Contrast is readable in every theme the product ships.
- [ ] Reduced-motion users get no large movement.
- [ ] Copy is plain, consistent with the rest of the product, and free of internal jargon.
- [ ] Destructive actions ask before acting, and say what will be lost.

Use a browser companion (role `browser`) to drive the walk if one is installed. Otherwise walk by hand and paste screenshots or console logs.

## Verdict

Start from FAIL. Report:

```
Design gate: PASS | FAIL at <head sha>
Target: <what you compared against>
Walked: <URL or local>, widths <list>, themes <list>
Findings: <severity> <what> <where>
```

Critical findings block the PR. Others follow the triage table in `orchestration`.
