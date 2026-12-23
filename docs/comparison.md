# How tokenburn compares

Checked on 23 December 2026 by reading the source of each project. Nothing was run against a real account.

## Short answer

No project found does what tokenburn does: read every tool's logs, credit each request to the **account** that paid for it, and show that beside the limits of all accounts.

The missing part everywhere is the account. Several projects read Oh My Pi (omp) logs, and several show limits for many accounts. None connects the two. omp's own `omp stats` has no account column, and [the request for one](https://github.com/can1357/oh-my-pi/issues/11668) was closed as stale.

This is the result of a search, not a proof. Private and unindexed projects cannot be found.

## The ten most-starred projects of this kind

| # | Project | Stars | What it is | Cost from logs | Cost by account | Limits by account | Menu bar |
|---|---|---|---|---|---|---|---|
| 1 | [CodexBar](https://github.com/steipete/CodexBar) | 23,879 | Mac app | Yes | By folder only | Yes | Yes |
| 2 | [ccusage](https://github.com/ccusage/ccusage) | 20,021 | Command line | Yes | No | No limits | No |
| 3 | [codeburn](https://github.com/getagentseal/codeburn) | 12,166 | Command line, apps | Yes | Claude Code only | Yes | Yes |
| 4 | [Claude-Code-Usage-Monitor](https://github.com/Maciek-roboblog/Claude-Code-Usage-Monitor) | 8,836 | Terminal, Claude only | Yes | No | Current login | No |
| 5 | [agentsview](https://github.com/kenn-io/agentsview) | 6,773 | Web and desktop app | Yes | No | No limits | No numbers |
| 6 | [tokscale](https://github.com/junhoyeo/tokscale) | 6,075 | Terminal, leaderboard | Yes | No | Yes | No |
| 7 | [Quotio](https://github.com/nguyenphutrong/quotio) | 4,938 | Account manager | No | No | Yes | Yes |
| 8 | [token-monitor](https://github.com/Javis603/token-monitor) | 4,898 | Desktop app | Yes | No | Yes | Yes |
| 9 | [OpenUsage](https://github.com/robinebers/openusage) | 4,748 | Mac app | No | From the provider | Yes | Yes |
| 10 | [Claude-Usage-Tracker](https://github.com/hamed-elfayome/Claude-Usage-Tracker) | 3,915 | Mac app | No | No | Yes | Yes |

All ten use the MIT licence.

Four projects have enough stars for this list but do a different job:

| Project | Stars | Why it is not in the list |
|---|---|---|
| [claude-hud](https://github.com/jarrodwatts/claude-hud) | 29,434 | A status line for the open Claude Code session. No other tools and no accounts |
| [claude-swap](https://github.com/realiti4/claude-swap) | 5,494 | Switches Claude logins. Shows limits per account but does not count tokens |
| [cost-xray](https://github.com/tigerless-labs/cost-xray) | 4,268 | A proxy that shows what is inside one request |
| [claude-devtools](https://github.com/matt1398/claude-devtools) | 4,098 | Inspects single Claude Code sessions |

AI gateways such as new-api are also left out. They sell or route model calls.

## What each does better, and what we took

| Project | Better than us at | Taken from it |
|---|---|---|
| CodexBar | Number of providers, signed releases, tests | Most limit checks, pace, refresh just after a reset |
| ccusage | Edge cases in Claude and Codex logs | Codex thread summaries, Claude advisor calls, priority tier at twice the price, side questions counted once |
| codeburn | Charts of limits over time, release process | More tools, a record of which Claude login was in use when |
| Claude-Code-Usage-Monitor | Live terminal view | Time when a limit runs out, shown only if that is before its reset |
| agentsview | Fast reading of growing logs | More tools, history that survives deleted logs, a note for models with no price |
| tokscale | Price sources, number of tools | More tools, long-prompt prices, waiting longer after each failed check |
| Quotio | Identifying an account by id and workspace | Volcengine, Crof and other checks, keeping the last good reading |
| token-monitor | Several computers at once, live updates | Checks for Asian providers |
| OpenUsage | Menu bar design, alerts | Even-pace mark on each bar, one shared limit on Claude checks |
| Claude-Usage-Tracker | Icon styles, account switching | Even-pace mark, one alert for each limit until it resets |

## What we do differently

- **Cost by account.** omp writes a credential id on each request. tokenburn turns it into the account, also for old logins and forked sessions. Codex goes by the account id in its log. Claude Code logs name no account, so tokenburn notes each change of login.
- **All omp requests.** agentsview, tokscale, token-monitor and CodexBar skip omp's `model_usage` records. On the machine used for this check, that is about 35,000 requests.
- **No imported duplicates.** Cline can import old Claude Code and Codex sessions, with their usage. tokenburn counts them once, in the tool they came from. We found no such check in the ten projects above.
- **One view.** Cost, tokens, repo, session, model and account filter each other in the dashboard.
- **Quiet by default.** No telemetry. ccusage and the codeburn apps send usage pings unless you turn that off, and OpenUsage's daily ping cannot be turned off.
- **Limit checks are opt-in.** A saved login goes only to its own provider, after you turn that check on. tokenburn never renews or changes a login, reads no browser cookies, and never sends a prompt to measure a limit. Claude-Usage-Tracker does send one as a fallback.

## Closest matches

| Project | Stars | Reads omp logs | Cost by account | Limits by account | Menu bar |
|---|---|---|---|---|---|
| [ClaudeBar](https://github.com/tddworks/ClaudeBar) | 1,625 | Yes | No, one total | Yes | Yes |
| [Pulse](https://github.com/qunqin24/Pulse) | 712 | Yes | No | Yes | Yes |
| [omarchy-quotatank](https://github.com/JanitorHead/omarchy-quotatank) | 3 | Yes | Names the account of live requests only | Yes | Linux only |
| [sharosoo/dotfile](https://github.com/sharosoo/dotfile) | 0 | Yes | A private script for one person's logins | Yes | Yes, without cost |
| [omp-usage](https://github.com/YellowFoxH4XOR/omp-usage) | 0 | No | No | Yes | Yes |
| [omp-usage-panel](https://github.com/dhkimxx/omp-usage-panel) | 0 | No | No | Yes | Yes |

## What people ask for

Reddit blocked full page reads, so these points come from search previews of the threads. Hacker News had few comments on these tools.

- Limits of several accounts without opening a session in each one: [r/codex](https://www.reddit.com/r/codex/comments/1xmkoer/how_i_check_codex_5h_and_weekly_limits_across).
- A warning before a limit stops the work: [r/SideProject](https://www.reddit.com/r/SideProject/comments/1trfb1v/i_built_a_free_macos_menu_bar_app_that_pins_your), [r/Windows11](https://www.reddit.com/r/Windows11/comments/1x3mcol/codex_minibar_10_see_every_ai_coding_limit_codex).
- A smaller app with each provider on or off: [r/ClaudeAI](https://www.reddit.com/r/ClaudeAI/comments/1w94w4o/a_smaller_menu_bar_app_for_claude_code_codex_and).
- One place for several accounts: [Hacker News](https://news.ycombinator.com/item?id=49154498).

## What we left out, and why

| Left out | Reason |
|---|---|
| Aider, OpenHands, Cortex Code, iFlow, QwenPaw, Zencoder, Windsurf, Muse Personal | No token counts found in the logs they keep |
| Cursor agent, Grok Bot, Freebuff in the terminal | Others guess tokens from text length. We show only real counts |
| Trae IDE, Capy, Codex Cloud, Vercel AI Gateway usage | The usage is only on their servers |
| Magpie, OpenCodex | They repeat requests that other tools already log |
| Limits for Azure OpenAI and Groq | Reading them spends quota or needs a browser session |
| Limits for Google AI Ultra, MuseAI, CodeBuddy | No stable way to read them without renewing a login or scraping a page |
| Using a saved reset from the app | It cannot be undone. Use the provider's own tool |

## What we can still pick up

1. A signed release, so nobody has to build the app.
2. A chart of each limit over time (Quotio, codeburn).
3. Reading only the new end of a growing log (agentsview).
4. A tray app for Windows and Linux. The dashboard already works there in principle, but it has only been tested on macOS.
