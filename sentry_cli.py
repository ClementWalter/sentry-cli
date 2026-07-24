#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.11"
# dependencies = ["requests", "click"]
# ///
"""Terminal reader for Sentry issues and events via the Sentry HTTP API.

Purpose: let a coding agent go from a Slack/Grafana/Vercel alert straight to the
underlying Sentry issue — list issues by tag query, inspect an issue, and read
event-level tags/stacktrace — without opening the web UI.

Auth: a Sentry auth token with (at least) `event:read`, `project:read`,
`org:read` scopes. Read, in order, from:
  1. env var SENTRY_AUTH_TOKEN
  2. config file ~/.config/sentry-cli/config.json  ({"token","org","base_url"})
The token is a credential — it is never printed and never passed on argv.

Org/base default to the config file, then to the built-ins below. Sentry SaaS is
region-pinned; if calls 404/redirect, set base_url to the org's region host
(e.g. https://us.sentry.io/api/0 or https://de.sentry.io/api/0).
"""

import json
import logging
import os
import sys
from pathlib import Path

import click
import requests

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("sentry-cli")

# Org/project have no built-in defaults — supply them via the config file,
# the SENTRY_ORG / SENTRY_PROJECT env vars, or the --org / --project flags.
DEFAULT_BASE_URL = "https://sentry.io/api/0"
CONFIG_PATH = Path.home() / ".config" / "sentry-cli" / "config.json"


def _load_config() -> dict:
    # Config file is optional; env vars alone are enough to operate.
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text())
    return {}


def _token(config: dict) -> str:
    token = os.environ.get("SENTRY_AUTH_TOKEN") or config.get("token")
    if not token:
        raise click.ClickException(
            "No Sentry token. Set SENTRY_AUTH_TOKEN or write it to "
            f"{CONFIG_PATH} as {{\"token\": \"...\"}}. Create one at "
            "https://<org>.sentry.io/settings/account/api/auth-tokens/ "
            "with scopes event:read, project:read, org:read."
        )
    return token


def _session(config: dict) -> requests.Session:
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {_token(config)}"})
    return session


def _base_url(config: dict) -> str:
    # env override wins so a region switch needs no file edit.
    return os.environ.get("SENTRY_URL") or config.get("base_url") or DEFAULT_BASE_URL


def _get(session: requests.Session, url: str, **params) -> object:
    response = session.get(url, params=params or None, timeout=30)
    if response.status_code == 401:
        raise click.ClickException("401 Unauthorized — token invalid or missing scopes.")
    if response.status_code == 404:
        raise click.ClickException(
            f"404 Not Found — {url}. Check org/project slug, or set the region "
            "base_url (us/de) if this org is region-pinned."
        )
    response.raise_for_status()
    return response.json()


def _emit(payload: object, as_json: bool, render) -> None:
    # One rendering seam: --json dumps raw API shape, else a compact human view.
    if as_json:
        click.echo(json.dumps(payload, indent=2))
    else:
        render(payload)


@click.group()
@click.option("--org", default=None, help="Org slug (or config 'org' / SENTRY_ORG).")
@click.option("--project", default=None, help="Project slug (or config 'project' / SENTRY_PROJECT).")
@click.pass_context
def cli(ctx: click.Context, org: str | None, project: str | None) -> None:
    """Read Sentry issues and events from the terminal."""
    config = _load_config()
    ctx.obj = {
        "config": config,
        "session": _session(config),
        "base": _base_url(config),
        "org": org or config.get("org") or os.environ.get("SENTRY_ORG"),
        "project": project or config.get("project") or os.environ.get("SENTRY_PROJECT"),
    }


def _require(obj: dict, key: str) -> str:
    # org/project are needed by every real command but have no default — fail
    # with a clear message rather than building a URL with a literal "None".
    value = obj.get(key)
    if not value:
        raise click.ClickException(
            f"No {key}. Set it via --{key}, the config file ({CONFIG_PATH}), "
            f"or the SENTRY_{key.upper()} env var."
        )
    return value


@cli.command()
@click.pass_context
def whoami(ctx: click.Context) -> None:
    """Verify the token and print the authenticated user + accessible orgs."""
    obj = ctx.obj
    me = _get(obj["session"], f"{obj['base']}/")
    click.echo(json.dumps(me, indent=2))


@cli.command()
@click.pass_context
@click.option("--json", "as_json", is_flag=True, help="Raw JSON output.")
def projects(ctx: click.Context, as_json: bool) -> None:
    """List projects in the org (to discover exact slugs)."""
    obj = ctx.obj
    data = _get(obj["session"], f"{obj['base']}/organizations/{_require(obj, 'org')}/projects/")

    def render(rows: list) -> None:
        for row in rows:
            click.echo(f"{row.get('slug'):30} id={row.get('id')}  {row.get('platform')}")

    _emit(data, as_json, render)


@cli.command()
@click.argument("query", default="")
@click.option("--period", default="14d", help="statsPeriod, e.g. 24h, 14d, 90d.")
@click.option("--limit", default=25, help="Max issues to return.")
@click.option("--sort", default="freq", help="date|new|freq|user (default freq).")
@click.option("--json", "as_json", is_flag=True, help="Raw JSON output.")
@click.pass_context
def issues(
    ctx: click.Context, query: str, period: str, limit: int, sort: str, as_json: bool
) -> None:
    """List issues matching a Sentry search QUERY (e.g. 'level:error is:unresolved')."""
    obj = ctx.obj
    url = f"{obj['base']}/projects/{_require(obj, 'org')}/{_require(obj, 'project')}/issues/"
    data = _get(obj["session"], url, query=query, statsPeriod=period, limit=limit, sort=sort)

    def render(rows: list) -> None:
        if not rows:
            click.echo("No issues match.")
            return
        for row in rows:
            click.echo(
                f"[{row.get('shortId')}] id={row.get('id')} "
                f"count={row.get('count')} users={row.get('userCount')} "
                f"level={row.get('level')} status={row.get('status')} "
                f"lastSeen={row.get('lastSeen')}"
            )
            click.echo(f"    {row.get('title')}")
            click.echo(f"    {row.get('culprit')}")
            click.echo(f"    {row.get('permalink')}")

    _emit(data, as_json, render)


@cli.command()
@click.argument("issue_id")
@click.option("--json", "as_json", is_flag=True, help="Raw JSON output.")
@click.pass_context
def issue(ctx: click.Context, issue_id: str, as_json: bool) -> None:
    """Show one issue's detail (counts, first/last seen, tag distribution)."""
    obj = ctx.obj
    data = _get(
        obj["session"],
        f"{obj['base']}/organizations/{_require(obj, 'org')}/issues/{issue_id}/",
    )

    def render(row: dict) -> None:
        click.echo(f"[{row.get('shortId')}] {row.get('title')}")
        click.echo(f"  count={row.get('count')} users={row.get('userCount')} "
                   f"status={row.get('status')} level={row.get('level')}")
        click.echo(f"  firstSeen={row.get('firstSeen')} lastSeen={row.get('lastSeen')}")
        click.echo(f"  {row.get('permalink')}")

    _emit(data, as_json, render)


@cli.command()
@click.argument("issue_id")
@click.option("--json", "as_json", is_flag=True, help="Raw JSON output.")
@click.pass_context
def latest(ctx: click.Context, issue_id: str, as_json: bool) -> None:
    """Show the latest event of an issue — tags + exception message (root-cause view)."""
    obj = ctx.obj
    data = _get(
        obj["session"],
        f"{obj['base']}/organizations/{_require(obj, 'org')}/issues/{issue_id}/events/latest/",
    )

    def render(event: dict) -> None:
        click.echo(f"eventID={event.get('eventID')} dateCreated={event.get('dateCreated')}")
        click.echo(f"message={event.get('message') or event.get('title')}")
        tags = {t.get("key"): t.get("value") for t in event.get("tags", [])}
        click.echo("tags:")
        for key, value in sorted(tags.items()):
            click.echo(f"  {key}={value}")
        # Surface the exception value(s) — the actual error text.
        for entry in event.get("entries", []):
            if entry.get("type") == "exception":
                for value in entry.get("data", {}).get("values", []):
                    click.echo(f"exception: {value.get('type')}: {value.get('value')}")

    _emit(data, as_json, render)


if __name__ == "__main__":
    try:
        cli()
    except click.ClickException:
        raise
    except requests.RequestException as error:
        logger.error("Request failed: %s", error)
        sys.exit(1)
