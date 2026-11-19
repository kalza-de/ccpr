---
id: gdpr
title: GDPR
criteria:
  - tags: [security]
    criterion:
      type: review
      by: security-master
      fresh: true
      check: >-
        .ccpr-docs/project/security.md `## Data Protection` has a processing inventory:
        data category, purpose, legal basis (Art. 6; Art. 9 for special categories),
        retention/deletion period, storage location. Every data store of
        .ccpr-docs/project/architecture.md appears in it, or the section states
        "no personal data" with a reason.
  - tags: [security]
    criterion:
      type: review
      by: security-master
      fresh: true
      check: >-
        .ccpr-docs/project/security.md `## Data Protection`: personal data stays in the
        EU/EEA or a transfer basis is named. Every third party that receives
        personal data is listed as a processor. Access, erasure and export each
        have a technical path.
  - tags: [implementation, review]
    criterion:
      type: review
      by: security-master
      check: >-
        The diff puts no personal data into logs, error messages, test fixtures
        or committed files. Every new personal-data field and every new data flow
        to a third party is in the processing inventory of
        .ccpr-docs/project/security.md.
  - tags: [qa]
    criterion:
      type: manual
      check: >-
        Privacy notice, records of processing (Art. 30) and data processing
        agreements with every processor named in .ccpr-docs/project/security.md exist
        or are tracked as work items.
---
# GDPR

Data protection checks, bound to the phases whose tags they name.
