"""Ask whichever model the owner configured; there is no default. Both kinds of the saddlery convention (section 7,
helpers/engine.py) are supported: a command line agent, or an OpenAI-compatible endpoint.

Command: `BOARD_ENGINE` (a command line, split like a shell would) or `[engine] command = [...]` in config.toml.
`{system}`, `{prompt}` and `{max_tokens}` are replaced in the arguments. Without `{system}` the instructions are put
before the prompt; without `{prompt}` the text goes to stdin.
Endpoint: `BOARD_ENGINE_URL` + `BOARD_ENGINE_MODEL` (+ `BOARD_ENGINE_KEY_ENV`, the name of the variable holding the key),
or `[engine] type = "openai"`.

A command may report more than success or failure: exit 3 for an answer without valid JSON, exit 4 for an exhausted
usage limit (with a stderr line `[tool] ...limit... {json}` giving `reprise`, the epoch when it resets), and
`[tool] name` on stderr to say which model answered. `tool` is the file name of the command.

Optionally a second command serves some tasks, chosen by a probe: `BOARD_ENGINE_LOCAL` is used for a task when the
output of `BOARD_ENGINE_PROBE` is listed in `BOARD_ENGINE_LOCAL_<TASK>` (a local model when it is loaded, for example).
"""
import json
import os
import re
import shlex
import subprocess
import time
import urllib.error
import urllib.request

import config

BAD_JSON = 3
LIMIT = 4
NOT_CONFIGURED = 'no model engine configured: set BOARD_ENGINE, BOARD_ENGINE_URL or [engine] in config.toml'


class UsageLimit(RuntimeError):
    """The engine reached its usage limit: nothing is written nor marked, the next run takes it all up again."""

    def __init__(self, lim, name="Model usage limit"):
        self.lim = lim
        super().__init__(f"{name} ({lim.get('libelle', 'usage limit')}), resets around {lim.get('heure', '?')}")


class Result:
    def __init__(self, code, out="", err="", tag="engine", by="?"):
        self.returncode, self.stdout, self.stderr, self.tag, self.by = code, out, err, tag, by


def _argv(text_value):
    return [os.path.expandvars(os.path.expanduser(x)) for x in shlex.split(text_value)]


def settings():
    """The engine as {"type": "command", "command": [...]} or {"type": "openai", ...}, {} when none is set."""
    if config.get("BOARD_ENGINE"):
        return {"type": "command", "command": _argv(config.get("BOARD_ENGINE"))}
    if config.get("BOARD_ENGINE_URL"):
        return {"type": "openai", "base_url": config.get("BOARD_ENGINE_URL"), "model": config.get("BOARD_ENGINE_MODEL"),
                "api_key_env": config.get("BOARD_ENGINE_KEY_ENV")}
    table = dict(config.ENGINE)
    if table.get("type") == "command" and table.get("command"):
        table["command"] = [os.path.expanduser(str(x)) for x in table["command"]]
        return table
    if table.get("type") == "openai" and table.get("base_url"):
        return table
    return {}


_PROBE = {}


def probe():
    """First word of the probe command's output, asked once per process; "" without a probe or when it fails."""
    command = config.get("BOARD_ENGINE_PROBE")
    if not command:
        return ""
    if command not in _PROBE:
        try:
            _PROBE[command] = subprocess.run(_argv(command), capture_output=True, text=True, timeout=30).stdout.strip()
        except Exception:  # noqa: BLE001
            _PROBE[command] = ""
    return _PROBE[command]


def use_local(task):
    """Does the local command serve this task now?"""
    if not config.get("BOARD_ENGINE_LOCAL"):
        return False
    answer = probe()
    return bool(answer) and answer in config.names(f"BOARD_ENGINE_LOCAL_{task.upper()}")


def run(system, prompt, task, max_tokens=4000, timeout=1200):
    """One call. Returns a Result; `subprocess.TimeoutExpired` and `OSError` of a command are left to the caller."""
    engine = {"type": "command", "command": _argv(config.get("BOARD_ENGINE_LOCAL"))} if use_local(task) else settings()
    if not engine:
        raise RuntimeError(NOT_CONFIGURED)
    if engine["type"] == "openai":
        return _openai(engine, system, prompt, max_tokens, timeout)
    argv = list(engine["command"])
    tag = os.path.basename(argv[0])
    inline_system, inline_prompt = any("{system}" in x for x in argv), any("{prompt}" in x for x in argv)
    if not inline_system:
        prompt = f"{system}\n\n{prompt}"
    values = {"{system}": system, "{prompt}": prompt, "{max_tokens}": str(max_tokens)}
    argv = [re.sub(r"\{(?:system|prompt|max_tokens)\}", lambda m: values[m.group(0)], x) for x in argv]
    p = subprocess.run(argv, input="" if inline_prompt else prompt, capture_output=True, text=True, timeout=timeout)
    by = (re.findall(r"\[" + re.escape(tag) + r"\] (\w+)", p.stderr or "") or ["?"])[-1]
    return Result(p.returncode, p.stdout, p.stderr or "", tag, by)


def _openai(engine, system, prompt, max_tokens, timeout):
    model = engine.get("model") or ""
    headers = {"Content-Type": "application/json"}
    variable = engine.get("api_key_env")
    if variable:
        headers["Authorization"] = f"Bearer {os.environ.get(variable, '')}"
    body = {"model": model, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    request = urllib.request.Request(engine["base_url"].rstrip("/") + "/chat/completions", data=json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            text_value = json.load(answer)["choices"][0]["message"]["content"] or ""
    except urllib.error.HTTPError as e:
        if e.code != 429:
            return Result(2, err=f"HTTP {e.code}", tag="endpoint", by=model)
        wait = e.headers.get("Retry-After", "")
        lim = {"libelle": "usage limit", "reprise": time.time() + (int(wait) if wait.isdigit() else 3600)}
        lim["heure"] = time.strftime("%H:%M", time.localtime(lim["reprise"]))
        return Result(LIMIT, err="[endpoint] usage-limit " + json.dumps(lim), tag="endpoint", by=model)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        return Result(2, err=f"{type(e).__name__}: {e}"[:300], tag="endpoint", by=model)
    return Result(0, text_value, "", "endpoint", model)


def check_limit(result, name="Model usage limit"):
    """Raises UsageLimit when the engine answered with the limit code."""
    if result.returncode != LIMIT:
        return
    for line in reversed((result.stderr or "").splitlines()):
        m = re.match(r"\[[^\]]+\] [\w-]*limit[\w-]* (\{.*\})\s*$", line)
        if m:
            try:
                raise UsageLimit(json.loads(m.group(1)), name)
            except ValueError:
                break
    raise UsageLimit({"libelle": "usage limit", "reprise": time.time() + 3600, "heure": "in 1 h"}, name)


def parse_json(text_value):
    """The JSON of an answer, code fences and surrounding words left aside. Raises ValueError."""
    try:
        return json.loads(text_value)
    except ValueError:
        m = re.search(r"[\[{].*[\]}]", text_value or "", re.S)
        if not m:
            raise
        return json.loads(m.group(0))
