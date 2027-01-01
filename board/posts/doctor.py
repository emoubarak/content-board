"""Is everything the posts need in place? No call to Buffer, X or a model."""
import os, sys

from posts import common, hub, xapi


def checks() -> list[tuple[str, str, str]]:
    """(status, name, detail) with status ok, warning or failure."""
    version = sys.version_info
    out = [("ok" if version >= (3, 11) else "failure", "python", f"{version.major}.{version.minor}"),
           ("ok", "config", str(common.CONFIG) if common.CONFIG.exists() else "defaults (no file)")]
    accounts = []
    for name in common.account_names():
        try:
            accounts.append(common.account(name))
        except (common.Refused, ValueError) as error:
            out.append(("failure", "account", str(error)))
    out.append(("ok" if accounts else "warning", "accounts", f"{len(accounts)} in {common.ACCOUNTS}"))
    kind = common.engine().get("type")
    out.append(("ok", "engine", kind) if kind else ("warning", "engine", "none: generate and replies will refuse"))
    if any(hub.wants(c) for c in accounts):
        if not hub.command():
            out.append(("warning", "hub", "an account asks for it and none is configured: review at the terminal"))
        else:
            try:
                out.append(("ok", "hub", f"{len(hub.paused())} task(s) paused"))
            except common.Refused as error:
                out.append(("failure", "hub", str(error)))
    x = [c for c in accounts if c.get("platform") == "x"]
    agents = os.environ.get("SOCIAL_AGENTS_CMD")
    if any(common.publisher(c) == "browser" or c.get("farcaster") or c.get("replies") for c in x):
        ready = bool(agents) and os.access(common.expand(agents), os.X_OK)
        out.append(("ok" if ready else "warning", "browsie", agents or "SOCIAL_AGENTS_CMD not set"))
    for c in x:
        if common.publisher(c) == "api":
            ready = bool(os.environ.get("X_CLIENT_ID")) and xapi.token_file(c["id"]).is_file()
            out.append(("ok" if ready else "failure", f"x api {c['id']}",
                        "connected" if ready else f"set X_CLIENT_ID and run {common.COMMAND} x-login {c['id']}"))
    if len(x) < len(accounts) and not (os.environ.get("BUFFER_API_KEY") and os.environ.get("BUFFER_ORGANIZATION_ID")):
        out.append(("warning", "buffer", "BUFFER_API_KEY or BUFFER_ORGANIZATION_ID not set: LinkedIn cannot be sent"))
    return out


def results() -> list[tuple[str, str, str]]:
    try:
        return checks()
    except Exception as error:  # a crashing check is a failure, never a traceback
        return [("failure", "checks", f"{type(error).__name__}: {error}")]
