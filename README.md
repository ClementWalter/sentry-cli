# sentry-cli

A tiny terminal reader for [Sentry](https://sentry.io) issues and events, built
so a coding agent (or a human) can go from an alert (Slack / Grafana / Vercel /
etc.) straight to the underlying Sentry issue — list issues by tag query, inspect
an issue, and read event-level tags and exception text — **without opening the
web UI**.

It's a single [PEP 723](https://peps.python.org/pep-0723/) script that runs with
[`uv`](https://docs.astral.sh/uv/); dependencies are declared inline, so there's
nothing to install.

> Note: this is distinct from the official `@sentry/cli`, which targets releases
> and source-map uploads. This tool is a thin, read-only client over Sentry's
> HTTP API for **investigating** issues from the terminal.

## Usage

```bash
uv run ./sentry_cli.py <command> [options]
```

| Command | What it does |
| --- | --- |
| `issues "<query>" [--period 24h] [--sort freq] [--json]` | List issues matching a Sentry search query. Any `setTag` key is searchable, e.g. `level:error`, `environment:production`, `route:api`. |
| `issue <issue_id> [--json]` | One issue's detail: counts, first/last seen, permalink. |
| `latest <issue_id> [--json]` | The issue's most recent event — tags + exception type/message (the root-cause view). |
| `projects [--json]` | List projects in the org (discover exact slugs/ids). |
| `whoami` | Verify the token; print the authenticated identity. |

Global `--org <slug>` / `--project <slug>` override the config/env values.

### Alert → root-cause flow

```bash
# 1. Widen the search around the alert window, by whatever tags the app sets.
uv run ./sentry_cli.py issues "level:error" --period 24h --json

# 2. Read the top issue's latest event to see the actual exception + tags.
uv run ./sentry_cli.py latest <issue_id>
```

## Authentication

Create a Sentry auth token at
`https://<your-org>.sentry.io/settings/account/api/auth-tokens/` with scopes
`event:read`, `project:read`, `org:read`.

The token is read from, in order:

1. the `SENTRY_AUTH_TOKEN` environment variable
2. `~/.config/sentry-cli/config.json`

It is never printed and never passed on the command line.

Org and project have **no built-in defaults** — supply them via the config file,
the `SENTRY_ORG` / `SENTRY_PROJECT` environment variables, or the
`--org` / `--project` flags.

Example `~/.config/sentry-cli/config.json` (`chmod 600`):

```json
{ "token": "sntryu_...", "org": "your-org-slug", "project": "your-project-slug" }
```

Sentry SaaS is region-pinned. If commands return 404 or redirect, set the region
host in the config `base_url` (e.g. `https://us.sentry.io/api/0` or
`https://de.sentry.io/api/0`) or via the `SENTRY_URL` environment variable.

Verify the setup:

```bash
uv run ./sentry_cli.py whoami
```

## Use as a Claude Code skill

`SKILL.md` makes this discoverable as a [Claude Code](https://claude.com/claude-code)
skill. Drop the folder into `~/.claude/skills/sentry-cli/` and Claude can invoke
it directly when you point it at a Sentry issue or a production error spike.

## License

[MIT](./LICENSE)
