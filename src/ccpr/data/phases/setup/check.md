---
id: check
agent: orchestrator
---
Verify the written config and get the human's sign-off. Performed by
the orchestrator directly.

1. Run `ccpr config show` and show the human what actually landed on
   disk. With an `instance` it prints the name, never the host from the
   credentials file; the self-test below names the host it contacts.
2. Run `ccpr init` -- not just the quick session-start checks -- so
   the self-test also verifies the configured work-item provider is
   actually reachable: for `youtrack`, that the token resolves and a
   real authenticated request succeeds; a broken token or an
   unreachable host must be reported as a failure here, never silently
   treated as "no tracker configured".
3. If either step reports a problem, go back to `ask`/`write` and fix
   it through `ccpr config write` again -- do not consider this phase
   done with a failing self-test.
4. Ask the human to confirm the printed summary is correct. Both "the
   tooling is green" and "the human confirmed it" are this recipe's
   definition of done -- see the `project-setup` recipe's "Definition
   of done" section for why they're recorded as two separate criteria.
