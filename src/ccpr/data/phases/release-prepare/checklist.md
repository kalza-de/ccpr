---
id: checklist
agent: devops
outputs:
  - .ccpr-docs/releases/{run}-prepare.md
constraints:
  - "Never write a secret value, token, or internal host name, address or URL into the checklist: name where a secret lives (the variable, the vault entry) and a host by its role (for example 'the production host'), not what it is."
  - "Every item is checkable (`- [ ]` or `- [x]`); an item that does not apply is marked `not applicable` with a reason, never deleted."
  - "Do not deploy, push or change the repository's version here: you only check and write."
  - "Add the sections listed below; leave `## Security Check` to the `security-check` step."
---
Write `.ccpr-docs/releases/<run>-prepare.md` (the run id is `ccpr status --json`'s `run`
field). Check each item against the project as it is; do not assume.

```markdown
# Release preparation: <milestone>

## Config and Secrets
- [ ] Every setting the new version needs exists in the target environment.
- [ ] Every secret it needs is in place, named by where it lives.

## Data Changes
- [ ] Schema or data migrations, in order, or `not applicable: <reason>`.
- [ ] How they are undone, or why they cannot be.

## Rollback Plan
- [ ] The concrete steps to return to the previous version.
- [ ] Who decides to roll back and on which signal.

## Version Tag and CI
- [ ] The version tag the release will carry, and that it is not yet taken.
- [ ] CI is green on the commit that will be released.
```

Run the checks you can (read the config, the CI result, the existing tags);
for one you cannot run, say so on its line instead of ticking it.
