# 0003 Credentials live outside the repository

- Status: Accepted
- Date: 29.09.2026

## Context

`ccpr.config.yml` is committed and reviewed like code, so whoever can
change it can also influence what runs from `.ccpr/`. In an earlier
design the config named an environment variable or file as the token
source and the host to send it to: one tampered line controlled both
which secret was read and where it went.

ccpr otherwise installs nothing into the user's home directory.

## Decision

**Split which tracker from which secret.**

- `ccpr.config.yml` names the provider and, for YouTrack, an `instance`
  (see below), `project`, the value maps, `milestone_mode` and `sprint_field`,
  never a token source and never a host. A `token_env`/`token_file` or a
  `base_url` there is rejected by the schema loader (no compatibility shim).
- Tokens live in a user-local credentials file
  (`scripts/ccpr/credentials.py`): `~/.config/ccpr/credentials.yml`,
  `%APPDATA%\ccpr\credentials.yml` on Windows, or the directory named by
  `CCPR_CONFIG_DIR` (for tests and containers).
- Entries are keyed by an instance name (below), and each carries the
  tracker's `base_url`. A token goes only to the host filed in its entry.
  No match is a hard failure, never a fuzzy match or a silent "no token".
- An entry whose key is not an instance name (the old URL-keyed form) makes
  the whole file invalid. The message names that key and the way out: delete
  that entry, then run `ccpr config write` with `instance` set in the config.

**Instance names.** A committed config must not carry a tracker host:
tracker hosts are usually not public, so a committed host leaks
infrastructure. The config names a symbolic `instance` (letters, digits,
`_`, `-`), required. The credentials file holds an entry keyed by that
name, which carries the `base_url` itself next to the token source. The
config cannot name a host at all, it can only pick among the user's own
local entries, so a tampered config cannot send a token anywhere the user
did not file it. Every transport rule above and the shape check apply to the
locally stored `base_url` in the same `resolve_token()` call that clears the
token for it, which also returns that `base_url`, so address and secret
cannot come from different reads. A name never matches a URL (names cannot
contain `:` or `/`). A missing entry is a hard failure naming the instance
and `ccpr config write`. `ccpr config show`, the session-start warning and failure messages
name the instance, not the host. `ccpr config write`
files the host under the name, and the answers file is validated before
anything is written. With the youtrack provider an invalid credentials file
stops `config write` before anything is written (a dry run too). Re-filing a name under a different host is not refused
but stated (`rebinding: <old> -> <new>`, dry run included), so the human sees
it in the command output they confirm. The `ccpr init` self-test names the host it is about
to contact, so the human sees where the secret goes.

**Rejected alternatives.**

- A `base_url` in `ccpr.config.yml`, with the credentials keyed by the
  normalised URL. It was the first form. Tracker hosts are usually not
  public, so a committed host leaks infrastructure, for other ccpr users
  too. It is removed: a config with `base_url` is refused, and so is a
  credentials file with a URL-keyed entry (no warning period, no ignore
  path).
- Leaving the whole config uncommitted (loses review and the protection of
  the sprint runner).
- A second, repo-side alias table (puts the host back in the repo).

This is a **deliberate exception** to the rule that ccpr installs
nothing into the home directory: secrets must not be versioned, so the
one file outside the repo is the point.

**Transport rule.**

- `base_url` must be `https`.
- Plain `http` is allowed only for a loopback host (`localhost`,
  `127.0.0.1`, `::1`) or a literal private IP (`10.0.0.0/8`,
  `172.16.0.0/12`, `192.168.0.0/16`, `fd00::/8`). Never a hostname (no DNS
  resolution happens), a public IP, or CGNAT `100.64.0.0/10` (shared ISP
  space). Userinfo, IPv4-mapped IPv6, zone ids and malformed brackets
  are rejected, not unwrapped.
- For a private IP, the token is sent only if the user-local credentials
  entry sets `allow_insecure_http: true`. That field is never valid in
  the versioned config, which could otherwise grant itself the
  exemption. Loopback needs no opt-in; https ignores it.
- `classify_plain_http_host()` (`scripts/ccpr/schema/config.py`) is the
  single classifier. The schema check and `resolve_token()` both call it,
  so they cannot drift. `resolve_token()` is deny-by-default: any scheme
  it does not know, including none or protocol-relative, is refused.
- `base_url_shape_problem()` (`scripts/ccpr/schema/config.py`) is the one
  check, used by the schema, by `normalize_base_url()` and by `resolve_token()`,
  that refuses a `base_url` the URL parsers read differently from the
  connecting client: userinfo, a query or fragment, a backslash,
  whitespace or control characters, and `%` in the host. Without it a
  token filed for one host could be sent to another
  (`https://legit.example:443@evil.example`).
- `token_env` must be an environment variable name
  (`^[A-Za-z_][A-Za-z0-9_]*$`), so an entry cannot carry prose. An older
  entry that is no longer a valid name makes the whole credentials file
  fail to load (pre-1.0, accepted: edit the file by hand).
- `ccpr config show` and the session-start brief warn whenever the
  opt-in is active. Token values are never printed, only their source.
- `ccpr config write` states the exact source-to-host binding before
  touching a token, in dry-run and real mode, so a tampered answers file
  cannot bind a secret to another host unseen.

**The person's login.** An entry may carry `login`: the person's own
tracker login, which the engine uses as the assignee of work items they
start (ADR 0002). It lives in this file, never in `ccpr.config.yml`: it
identifies a person, not the project, and a committed value would name
the same person for everyone. It is not a secret and not checked against
the tracker when stored, so a wrong login shows up as the tracker's
rejection, with the login named, at the first assignment. Without it the
engine sets no assignee. Leading or trailing whitespace is rejected. Writing an entry without a
`login` keeps the one already filed, and `ccpr config write` shows the login in
its binding line (dry-run and `--json` too). Rejected: deriving the person from the git
e-mail, and using the token's owner (the shared account).

**File safety.** Directory and file are created `0700`/`0600` from the
first byte. A symlinked, foreign-owned or group/world-writable
directory or file is refused (Windows checks symlinks only). A
credentials directory inside the project is refused, so a project-level
`.envrc` cannot point `CCPR_CONFIG_DIR` back into the checkout.

## Consequences

- A reviewed config change cannot exfiltrate a secret by itself.
- Each user configures a token once per machine; CI must provide the
  credentials file or `CCPR_CONFIG_DIR`.
- Every current and future provider must resolve tokens through this
  module.

## Accepted risks

- `allow_insecure_http` is sound only if the route to that private IP is
  encrypted end to end (a VPN, say). ccpr cannot verify that. With the
  tunnel down and the address reused on the local network, the token
  goes in clear text to whoever holds it.
- Whoever can edit `ccpr.config.yml` can still point at a different,
  already-configured tracker, add `recipe_sources`, or change the
  `commands` a gate runs. Review it like code.
- `ccpr config write` files a binding (host to token source) from its
  answers file without a code-level confirmation. The dry-run, the diff
  with its binding line and the human's explicit confirmation in the
  setup recipe guard against a mistaken binding, not a deliberate one. A
  main session steered by injected text could file `https://evil.example`
  against any local secret, but with Bash it can read and send that
  secret directly, so no gate on `config write` would close the path:
  every hook text rule is bypassable by indirection (*superseded note: the hook text rule is gone, [ADR 0010](0010-wall-check-request.md); the argument holds for permission rules too*), and the credentials
  file lies outside the project root. Stopping a steered main session is
  the job of Claude Code's own permission prompts, not of ccpr. What
  ccpr does keep is that the token value never enters the conversation:
  the orchestrator only ever names a token source.
