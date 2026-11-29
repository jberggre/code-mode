# CodeMode

A small desktop widget that shows how much of each AI coding allowance you have
left, in one place: **Freebuff, GitHub Copilot, Claude, OpenAI Codex, Cursor and
Google Antigravity**, plus any other provider you point it at.

It reads the credentials the official tools on your machine already saved, so
there is no separate login and no token to paste. Nothing is uploaded anywhere
except the provider's own usage request.

```
┌──────────────────────────────┐
│ ● CodeMode usage      ↻ ⚙ ▾ ✕ │
│ ┌──────────────────────────┐ │
│ │ Freebuff  [Full access]     │ │
│ │ Today        2 / 6 sessions│ │
│ │ ████░░░░░░░░░░░░░  33% used│ │
│ │ resets in 5h 12m           │ │
│ └──────────────────────────┘ │
│ Updated just now   6 providers│
└──────────────────────────────┘
```

## Run it

Requires Python 3.10+.

```powershell
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m app.main
```

Or double-click **`start-widget.cmd`** for the same thing without a console
window. **Start with Windows** in settings uses `run_widget.py --hidden` under
`pythonw.exe`, so no console flashes and the widget starts in the tray.

The first run writes `providers.json` in the project root, next to `app\`, with
the six built-in providers enabled. Edit that file or click **⚙** to change
providers and options. Saving the settings dialog reloads the config
immediately; after a manual edit, restart the widget (↻ only refreshes
numbers).

Window behaviour: drag the title bar to move, double-click it to collapse,
**✕** hides to the tray, and the tray menu has *Show / hide*, *Refresh now*,
*Settings*, *Connect your providers…*, *Always on top* and *Quit*. Size,
position and collapsed state are remembered. Right-click a card for *Ping this
provider*, *Copy usage* and *Open usage page*.

## Connected providers only

The widget shows only the providers whose local sign-in CodeMode can read.
The rest are not left behind as empty cards: a **Connect N more providers…**
button under the list opens the **Connect your providers** screen. It lists
every configured provider, the credential source CodeMode found (or the command
that fixes it), and a **Recheck** button. The same screen is in the tray menu
and under **Settings → Diagnostics**. Sign in with the provider's own CLI,
press **Recheck**, and its card joins the widget without a restart.

A provider whose credential exists but is broken still gets a card with the
error and the command to fix it; only missing sign-ins are tucked away.
Disabled entries stay off the widget and out of the connect list's counts.

## Manual Ping mode

**Refresh automatically** is on by default. Turn it off and CodeMode stops
polling: no request is sent at startup, on a timer, or when settings are saved.
Cards show the last cached readings if there are any, otherwise *Not checked
yet*, and a **Ping** button appears in the footer. Pressing it checks every
enabled provider once. The title-bar ↻, the tray's *Refresh now* and each
card's *Ping this provider* are explicit checks too.

This is for people whose quota requests should happen only on demand. A ping is
read-only from CodeMode's side; it never submits a model request of its own.
The mascots sleep until one is pressed.

## Settings

Click **⚙** for the settings dialog. Everything is stored in the `options`
object of `providers.json`, so the same switches can be set by hand.

| Option | What it does |
| --- | --- |
| **Refresh automatically** | Poll every provider on the chosen interval. Off means only the Ping button and other explicit refresh actions fetch. |
| **Refresh every** | Polling interval when automatic refresh is on (1, 5, 15, 30 or 60 minutes). |
| **Always on top** | Keep the widget above other windows (also in the tray menu). |
| **Mascots** | Off, provider CLI mascots, or random critters. They sleep between pings, then climb down and draw the new bars in chalk. |
| **Compact cards** | Show only each provider's tightest quota window. |
| **Expand on hover** | In compact mode, reveal every window while the pointer is over the widget. |
| **Collapse when the pointer leaves** | Shrink to the title bar 450 ms after the pointer leaves, and open again when it hovers the title bar. Menus and dialogs are ignored. |
| **Transparent background** | Let the desktop and windows behind the widget show through the panel and cards. |
| **Show remaining** | Read allowances as what is left instead of what is used. |
| **Hide unlimited rows** | Drop Chat/Completions-style rows that have no limit. |
| **Quota runway** | Add a local forecast under a window when recent readings show it is likely to run out before its reset. |
| **Remember last readings** | Show cached values immediately at launch, tagged `cached · HH:MM`. |
| **Threshold alerts** | Tray notification when a window crosses 90% or 100% (configurable via `alert_thresholds`), plus a one-per-reset warning if the runway forecast projects exhaustion before reset. |
| **Tray icon shows usage** | Draw the worst percentage as a coloured ring on the tray icon. |
| **Tray tooltip breakdown** | List each provider's worst percentage when hovering the tray icon. |
| **Hide over fullscreen apps** | Hide while a game or fullscreen video is focused (Windows). |
| **Start with Windows** | Add/remove the `CodeMode` value under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. |
| **Global hotkey** | `Ctrl+Alt+U` shows or hides the widget from anywhere (Windows). |
| **Local usage endpoint** | Serve read-only JSON on `127.0.0.1` for scripts, Stream Deck or Rainmeter. |
| **Port** | Loopback port for that endpoint (default `8787`). |

A provider can override `compact`, `expand_on_hover`, `show_remaining` and
`hide_unlimited` in its own `"options"` object:

```json
{ "type": "claude", "label": "Claude", "options": { "show_remaining": true } }
```

### Mascots

Set `mascots` to `"cli"` (the default), `"random"` or `"off"`.

- **CLI mascots** use the best available source for each provider:
  - **Freebuff** is **Buffy**, Freebuff's official green, headband-wearing
    character. Freebuff publishes Buffy on official merch but not as a clean
    sprite sheet, so the 30×20 version is a hand-drawn pixel reduction of that
    official design.
  - **Claude** is **Clawd**, Anthropic's official mascot. The widget uses six
    frames extracted from Anthropic's published Clawd pixel animations,
    including an official closed-eye frame for sleeping. The Clawd artwork is
    not redrawn.
  - **GitHub Copilot** gets an original purple rocket. GitHub retired the old
    Copilot mascot head in early 2026 and its brand guidance says not to reuse
    existing mascot imagery, so none is used here.
  - **Google Antigravity**, **OpenAI Codex** and **Cursor** get original
    characters drawn on the same 30×20 pixel grid: an astronaut, a green
    terminal creature and a blue pointer.
  All six are aligned to the same 30×20 canvas and share the same
  sleeping/running/adjusting animation states. See
  [`assets/mascots/official/README.md`](assets/mascots/official/README.md) for
  source links and attribution. CodeMode is unofficial and not endorsed by
  these companies.
- **Random critters** deterministically give each provider a cat, bunny, ghost,
  blob, frog or star with its own palette, so the same provider keeps the same
  friend across restarts.
- They sleep with little `z`s between pings, run while a provider is being
  checked, and when fresh data arrives they drop out of the header, land on the
  bar, and draw the new reading as a chalk stroke that follows their chalk tip.
  The sprite then flies back to its slot. Cached readings load asleep, without
  pretending a fresh ping happened.
- The animation timer only runs while the widget is visible and mascots are not
  off. With mascots off, bars snap directly to their new values.

### Local endpoint

With **Local usage endpoint** on, the widget serves:

```
GET http://127.0.0.1:8787/usage.json
```

It binds to loopback only, is read-only, and returns the same snapshot the
widget displays (including `from_cache` and `captured_at`). `/usage` is an
alias. A provider card with an error serves its error text rather than a made-up
number.

### State

The last good readings live outside the repo in
`%APPDATA%\CodeMode\cache.json` on Windows, or
`$XDG_STATE_HOME/codemode/cache.json` elsewhere. Recent percentage readings
used by the quota-runway forecast are kept beside it in `history.json`.
`CODEMODE_STATE_DIR` overrides the directory; delete either file to forget
those values. Alert dedupe keys are kept in the app's `QSettings` entry.

History is only recorded when a fresh provider response succeeds. Cached
readings, errors and unlimited rows are not recorded. Forecasts need at least
two readings spanning ten minutes; until then the card simply omits the runway.

## Where each number comes from

| Provider | Credential it reads | Quota source |
| --- | --- | --- |
| **Freebuff** | `~/.config/manicode/credentials.json` (Freebuff/Codebuff CLI), its OS keychain entry, or `FREEBUFF_TOKEN` | `www.codebuff.com/api/v1/freebuff/session` — today, 5-day, plan period, premium sessions |
| **GitHub Copilot** | `gh auth token` (GitHub CLI), or `GITHUB_COPILOT_TOKEN` | `api.github.com/copilot_internal/user` — premium requests, chat, completions |
| **Claude** | `~/.claude/.credentials.json` (Claude Code), or `CLAUDE_CODE_OAUTH_TOKEN` | `api.anthropic.com/api/oauth/usage` — 5-hour session, week, model weeks, extra usage |
| **Antigravity** | `~/.gemini/antigravity-cli/antigravity-oauth-token`, its OS keychain entry, or `ANTIGRAVITY_ACCESS_TOKEN` | `cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary` — Gemini and Claude/GPT 5-hour + weekly buckets |
| **Codex** | `~/.codex/auth.json` (Codex CLI), or `CODEX_ACCESS_TOKEN` + `CODEX_ACCOUNT_ID` | `chatgpt.com/backend-api/wham/usage` — 5-hour, weekly, model-specific and code-review limits |
| **Cursor** | `%APPDATA%\Cursor\User\globalStorage\state.vscdb` → `cursorAuth/accessToken` (same path shape on macOS/Linux), or `CURSOR_SESSION_TOKEN` | `api2.cursor.sh/aiserver.v1.DashboardService/GetCurrentPeriodUsage` — total, Auto, API and on-demand usage |

A card that cannot read its provider says why and what to run (for example
"Run `claude` once"). A provider with no sign-in at all is listed on the
**Connect your providers** screen instead of taking up a card.

**Codex** needs a ChatGPT OAuth session from `codex login`; a plain OpenAI API
key cannot read subscription rate limits. CodeMode reads the access token and
does not refresh or write `auth.json`. If the card says the sign-in expired,
run `codex login` again. Window labels come from the API's duration fields, not
from the primary/secondary slot names.

**Cursor** reads its session JWT from the editor's SQLite state database
read-only. The token is short-lived; if the card says it expired, open Cursor
(or run `agent login`) and ping again. The adapter uses Cursor's current-period
dashboard RPC and falls back to its legacy request-count endpoint only when the
newer route is unavailable.

**Antigravity** access tokens last about an hour. If the saved session also
contains its OAuth client id/secret, the widget refreshes the token itself. The
keychain copy usually does not, so CodeMode asks the official `agy` CLI to renew
it: after an expiry or a rejected token it runs `agy models` (read-only, no
shell, output discarded, 25-second timeout) at most once every five minutes,
then re-reads the keychain entry and retries. Set `"agy_refresh": false` on the
provider to turn that off, or `"agy_command"` to point at a different agy
binary. If agy cannot renew the session, the card says the sign-in expired and
running `agy` once fixes it. On Linux and Windows the session may live in the OS
credential store instead of the token file; CodeMode reads the keychain entry
when the `keyring` package is available.

**Freebuff** quota only appears once the account reports an allowance; a card
with "Freebuff reported no quota" means the session endpoint had no windows.

## Plugging in anything else

Any provider that can expose a URL or a command can join the widget. Both
expect the same small JSON document:

```json
{
  "plan": "Pro",
  "windows": [
    { "label": "Today", "used": 3, "limit": 10, "unit": "requests",
      "resets_at": "2026-12-01T00:00:00Z" },
    { "label": "Weekly", "percent": 42.5 },
    { "label": "Shared pool", "unlimited": true }
  ]
}
```

* `used` + `limit`, or `percent` (0–100, already "used"), or `unlimited`.
* `unit` is shown after the numbers (`requests`, `sessions`, `$`, …).
* `resets_at` is ISO-8601; the card turns it into a countdown.

Then add an entry:

```json
{ "type": "http",    "id": "other", "label": "Other", "url": "http://127.0.0.1:8787/usage",
  "headers": { "Authorization": "Bearer …" }, "timeout": 12 }

{ "type": "command", "id": "agy",   "label": "Antigravity (agy)",
  "command": "agy -p \"/quota\" --output-format json", "timeout": 20 }
```

`command` runs through the shell; its stdout must be the JSON above.
`providers.example.json` has the built-ins plus a disabled `http` example.

## Configuration

```json
{
  "refresh_minutes": 5,
  "always_on_top": true,
  "options": {
    "auto_refresh": true,
    "mascots": "cli",
    "compact": false,
    "expand_on_hover": false,
    "collapse_on_leave": false,
    "transparent": false,
    "show_remaining": false,
    "hide_unlimited": false,
    "runway": true,
    "alerts": true,
    "alert_thresholds": [90, 100],
    "tray_badge": true,
    "tray_tooltip": true,
    "hide_on_fullscreen": true,
    "hotkey": false,
    "start_with_windows": false,
    "local_api": false,
    "local_api_port": 8787,
    "cache": true
  },
  "providers": [
    { "type": "codex", "label": "Codex" },
    { "type": "cursor", "label": "Cursor" },
    { "type": "copilot", "token": "github_pat_…" }
  ]
}
```

Per-provider keys: `type` (required), `label`, `id`, `enabled`, `token`,
`token_file`, `options` (display overrides), and for `http`/`command`,
`url`/`command`, `headers`, `timeout`. Codex also accepts `account_id`; Cursor
accepts `plan` as a display override; Antigravity accepts `agy_refresh` (set
`false` to never launch `agy`) and `agy_command` (default `agy`).
`CODEMODE_CONFIG` or `--config` points the app at a different file.

Tokens pasted into `providers.json` stay local — the file is git-ignored — but
prefer the environment variables or the files the CLIs already write.

## Terminal check

When a card says something unexpected, ask the adapters directly:

```powershell
.venv\Scripts\python -m app.main --check
```

It prints every provider's plan, windows, percentages and reset countdowns
with the same errors the cards would show. `--render out.png` draws the widget
with sample data (useful for a screenshot without an account) and ignores the
cache. `--hidden` starts in the tray without showing the window.

To check the local credential sources without contacting a provider, run:

```powershell
.venv\Scripts\python -m app.main --diagnose
.venv\Scripts\python -m app.main --diagnose --json
```

This reports whether each provider's token file, environment variable, `gh`
session or Cursor state database is present and readable. It never prints the
token itself and never uses quota. The settings dialog has the same check under
**Diagnostics**, with **Check local credentials** and **Connect your
providers…** buttons.

## Tests

```powershell
.venv\Scripts\python -m unittest discover -s tests -t .
```

The tests use recorded response shapes: no network and no credentials needed.

## Limits

The quota endpoints are the ones the official clients use, not public APIs, so
a provider can change a field or retire a route at any time. Parsing is
defensive and shows an error instead of an invented number. The widget never
writes to any provider's credential store: it only reads what is already there.

Codex and Cursor are the most movable targets: Codex's `auth.json` and usage
payload are from the Codex CLI, and Cursor's state database and Connect RPC are
from the editor. When either changes shape, the card will say so and the Ping
button lets you retry without a background poll.
