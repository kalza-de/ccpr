---
id: accessibility
title: Accessibility
criteria:
  - tags: [ux]
    criterion:
      type: review
      by: qa-tester
      check: >-
        .ccpr-docs/project/ux.md `## Accessibility` names WCAG 2.2 AA as target and
        covers per screen: keyboard operation, visible focus, accessible
        names/labels, contrast in light and dark mode, no information by colour
        alone, reflow at 320 px, error identification. Deviations are listed as
        justified and accepted. Passes for `no-ui`.
  - tags: [implementation, review]
    criterion:
      type: review
      by: ux-designer
      check: >-
        UI changed by the diff meets the points of .ccpr-docs/project/ux.md
        `## Accessibility` (WCAG 2.2 AA) or the deviation is documented there.
        Passes when the diff changes no UI.
  - tags: [qa]
    criterion:
      type: review
      by: ux-designer
      check: >-
        .ccpr-docs/project/qa.md shows an automated accessibility check (e.g. axe) in
        light and dark mode and a keyboard-only walkthrough of the main flows,
        with findings and severity.
  - tags: [qa]
    criterion:
      type: manual
      check: >-
        An accessibility statement exists or is tracked as a work item, or is
        marked "not applicable" with a reason (e.g. no B2C service under the
        BFSG, micro-enterprise exemption).
---
# Accessibility

WCAG 2.2 AA checks, bound to the phases whose tags they name.
