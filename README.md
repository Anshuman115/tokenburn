# tokenburn

See what your AI coding tools use, what it would cost, and how much of each plan is left. For every account, not only for every tool.

- **Dashboard:** tokens and cost by harness, provider, account, model, repo, session and time.
- **Mac menu bar app:** limits, next resets and saved resets for each account, grouped by provider, with the cost so far today.

It reads the logs your tools already write. There is no sign-up and no telemetry. [How it compares](docs/comparison.md) with ten popular projects.

**Website:** [tokenburn.anshuman115.in](https://tokenburn.anshuman115.in)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/dashboard-dark.jpg">
  <img src="docs/dashboard-light.jpg" alt="The dashboard: a list of repos with their cost, a curve of the last 30 days, models, accounts under their provider with what is left of each limit, and time of day">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/plans-dark.jpg">
  <img src="docs/plans-light.jpg" alt="The Plans view: for each account, how many times the price of its plan was used, and a chart of how much was left of each limit over the last 30 days">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/panel-dark.jpg">
  <img src="docs/panel-light.jpg" alt="The menu bar panel three times: closed, with one account open, and with today open">
</picture>

## Download

**[Download Tokenburn for Mac](https://github.com/Anshuman115/tokenburn/releases/latest)** (macOS 14 or later). Open the file and drag Tokenburn to Applications. Nothing else to install: the app brings its own Python.

Or install it with one line in Terminal, which also updates an older version:

```sh
curl -fsSL https://raw.githubusercontent.com/Anshuman115/tokenburn/main/install.sh | sh
```

The app is not signed with an Apple certificate yet, so Apple has not checked it. Installed with the line above, it opens without a warning, because files downloaded in Terminal do not get the mark that makes macOS block them. You can read [the script](install.sh) first. If you downloaded it in a browser, macOS blocks it the first time:

1. Open Tokenburn, then close the warning with **Done**.
2. Open **System Settings > Privacy & Security** and scroll down to Security.
3. Click **Open Anyway** next to Tokenburn and confirm.

You do this once for each version you download. The app is built for Apple silicon and Intel, but has only been tested on Apple silicon.

Tokenburn sits in the menu bar. Click the total or an account to see more of it, and **Dashboard** to open the dashboard in your browser. The gear menu sets what the menu bar shows: today, the last hour, the lowest limit left, or only the icon. **Settings** has the choice between cost and tokens, for the panel and the menu bar together.

It can also notify you, once each time, when a limit gets low (you choose at what percentage), will run out before it resets, or is about to reset with half or more unused, and when a saved reset is about to expire.

## Run it from the source

```sh
python3 serve.py        # opens the dashboard at http://localhost:4777
menubar/build.sh        # builds menubar/build/Tokenburn.app
```

The dashboard needs only Python 3.11 or later. Python 3.14 also reads compressed logs, which newer Codex versions write. It has been tested on macOS only. Building the app needs the Xcode command line tools.

## What it supports

<details>
<summary><b>86 tools</b> for tokens and cost</summary>

Amp, Antigravity, Aside, Augment, Augure Code, Augure Desktop, bb, Cherry Studio, Claude Code, Claude Cowork, Cline, CodeBuddy, Codebuff, CodeWhale, Codex, Command Code, Crush, Cursor, DeepSeek Harness, Devin, Empryo, Evener, Factory Droid, Forge, Freebuff Desktop, fx, Gemini CLI, GitHub Copilot, GJC, Goose, gptme, Grok CLI, Hermes Agent, IBM Bob, IcodeMate, jcode, Junie, Kilo CLI, Kilo Code, Kimchi, Kimi CLI, Kimi Code, Kimi Work, Kiro CLI, Kiro IDE, LingTai TUI, LM Studio, MiMoCode, MiniMax Code, Mistral Vibe, Muse Code, Mux, Omnigent, Oh My Pi (omp), Open Code Review, Open Design, Open Interpreter, OpenClaude, OpenClaw, OpenCode, Pi, Piebald, Poolside, Posit Assistant, Positron Assistant, Prime Agent, Proma, QClaw, Qoder, Quick Desktop, Qwen Code, Raven, Reasonix, Roo Code, Senpi, Shelley, StepCode, Tau, Trae CLI, TraeX, Unsloth, Warp, WorkBuddy, ZCode, Zed, Zerostack.
</details>

<details>
<summary><b>128 plans and balances</b> for limits</summary>

Abacus AI, abliteration.ai, Aerostack, ai&, Aixy, Alibaba coding plan, Amp, Antigravity, Atlas Cloud, Augment, AWS Bedrock, Bifrost, Capy, Charm Hyper, Chatbox AI, Chutes, Claude, Claude Platform, ClawRouter, ClinePass, Codebuff, CodeRabbit, Codex, Command Code, Cosmic AI, Crof, Cursor, Cursor (browser cookie), Deepgram, DeepInfra, DeepSeek, Devin, Devin Desktop, DevPass, Doubao / Volcengine plan, ElevenLabs, Exa, Factory (Droid), fal, Fireworks, FLORA, Future AGI, Gemini, GitHub Copilot, GitKraken AI, GLM team plan, Google Developer Program, Grok, Grok Bot, Hark, Helmcode, Higgsfield, Hugging Face, IBM Bob, JetBrains AI, Kilo, Kimi Code, Kimi Code (API key), Kiro, Langdock, Linkup, LiteLLM, LithosAI, LLM Proxy, LongCat, Manus, Meshy, MiniMax plan, Mistral, Moonshot, Morse, Munito, Muse Code, NeuralWatt, New API relay, Notion AI, Nous Portal, Oh My Pi accounts, Ollama Cloud, Open Design, OpenAI API, OpenCode Go, OpenCode Zen, OpenRouter, Parallel, Perplexity, Poe, Proton Lumo, Qoder, Qwen Cloud, Raycast, Replicate, Sail Research, Sakana AI, SiliconFlow, SiliconFlow China, Sofya, Soniox, StepFun, Sub2API, Synthetic, T3 Chat, Tavily, TinyApi, Trae CN, Trae CN (IDE token), Tripo, TrustedRouter, TypeSafe, v0, Venice, Vercel AI Gateway, Vercel AI Gateway budget, Vertex AI, Warp, Wayfinder, Windsurf, WorkBuddy, WorkBuddy (token), X API, xAI API, Xiaomi MiMo, xKiro, Z.ai coding plan, ZCode coding plan, Zed, ZenMux, ZoomMate.
</details>

omp, Claude Code, Codex, Cline, Antigravity, Amp, Command Code, DeepSeek Harness, OpenCode and Pi were checked on real logs. The rest are built from the source and test data of the projects in [CREDITS.md](CREDITS.md). If one shows wrong numbers, please open an issue.

Tools that log no token counts are left out, because a guess would look like a fact. The [comparison](docs/comparison.md#what-we-left-out-and-why) lists them.

## Limits

If omp is installed, all accounts signed in to it show at once. Turn on others in the app's Settings, or here:

```sh
python3 status.py --sources             # what can be checked, and what is signed in on this computer
python3 status.py --on copilot
python3 status.py --set OPENROUTER_API_KEY   # then paste the key and press Return
python3 status.py --on openrouter
```

- Nothing is asked until you turn it on. A login then goes only to its own provider.
- tokenburn never changes or renews a login, reads browser cookies or uses a saved reset.
- macOS may ask before it lets tokenburn read a login from your keychain.
- Keys and plan prices you enter are kept in `~/.config/tokenburn/config.json`, which only you can read.
- AWS Bedrock costs $0.01 for each check, because Amazon charges for it. It is checked every six hours.
- Many of these provider pages are not official APIs. If one changes, the app shows a problem for it and keeps the others.

## Using the dashboard

- The list on the left shows repos. Click its heading to list models, accounts, harnesses or providers instead.
- Click anything to see only that: a repo, a model, an account, an hour, a weekday. Click it again to undo.
- Drag across the curve to zoom in, or click a point to open that day.
- **Sessions** lists the sessions behind the numbers. Click one to see it alone.
- **Plans** shows how each limit went over time. Type what you pay for a plan to see how many times its price you used.
- The browser's Back button undoes any change, and every view has its own link.

## Where the numbers come from

- **Cost** is what the tokens would cost at API prices, not what your plan costs. If a tool logs its own cost, that is used. Otherwise the price list from LiteLLM is, downloaded once a day.
- **No price known:** the model counts as $0, and the dashboard says so.
- **Copies count once:** forked, resumed and imported sessions repeat old requests.
- **omp accounts** come from the login id on each request.
- **Codex accounts** come from the account id in the log. Older logs have none and show as `unknown account`.
- **Claude Code** logs name no account. tokenburn notes which login is in use each time it runs. Use from before the first note goes to the first login it saw.
- **Old limits say so.** If a provider refuses a check, the last answer stays, dimmed, with its age. Click the account to see why.
- **History stays** when a tool deletes an old log. Rows that a tool deletes inside its own database are lost.
- **Limits over time** are recorded whenever tokenburn checks them, so they start on the day you first run it. If you use omp, its own older record is copied in once.

Usage data stays on your computer, in `~/Library/Application Support/tokenburn` (`~/.local/share/tokenburn` on Linux, `%APPDATA%\tokenburn` on Windows). The server answers only this computer.

## Adding a tool or plan

Add one file. It is picked up by itself.

- A tool: a file in `readers/` with a `READERS` list. The contract is in [readers/common.py](readers/common.py).
- A plan: a file in `limits/` with a `SOURCES` list. The contract is in [limits/common.py](limits/common.py).

Then run the checks:

```sh
python3 -m unittest discover -s tests -t .
uvx ruff check .
```

## Making a release

```sh
menubar/release.sh      # builds menubar/build/Tokenburn-<version>.dmg
```

With an Apple Developer ID certificate the same script signs the app and has Apple check it, so nobody has to click Open Anyway:

```sh
xcrun notarytool store-credentials tokenburn    # once: asks for your Apple ID, team and app password
IDENTITY="Developer ID Application: Your Name (TEAMID)" menubar/release.sh
```

## Licence

[MIT](LICENSE). Many log and limit formats come from other MIT projects, listed in [CREDITS.md](CREDITS.md).
