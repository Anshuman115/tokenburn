# tokenburn

See what your AI coding tools use, what it would cost, and how much of each plan is left. For every account, not only for every tool.

- **Dashboard:** tokens and cost by tool, provider, account, model, repo, session and time.
- **Mac menu bar app:** limits, next resets and saved resets for each account, with the cost so far today.

It reads the logs your tools already write. There is no sign-up, no telemetry and nothing to install besides Python. [How it compares](docs/comparison.md) with ten popular projects.

## Start

```sh
python3 serve.py        # opens http://localhost:4777
menubar/build.sh        # builds menubar/build/Tokenburn.app
```

Drag the app to Applications. It runs the scripts in this folder, so build it again if you move the folder.

You need Python 3.11 or later. Python 3.14 also reads compressed logs, which newer Codex versions write. The app needs macOS 14 and the Xcode command line tools. The dashboard has been tested on macOS only.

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
- Keys you enter are kept in `~/.config/tokenburn/config.json`, which only you can read.
- AWS Bedrock costs $0.01 for each check, because Amazon charges for it. It is checked every six hours.
- Many of these provider pages are not official APIs. If one changes, the app shows a problem for it and keeps the others.

## Using the dashboard

- Drag across the bars to zoom in. Click one bar to open that period.
- Drag the window on the small history strip to move the range.
- Click any name, weekday or hour to filter by it. Click again to remove it.
- Click a flow heading to pick several values.
- The browser's Back button undoes any change, and every view has its own link.

## Where the numbers come from

- **Cost** is what the tokens would cost at API prices, not what your plan costs. If a tool logs its own cost, that is used. Otherwise the price list from LiteLLM is, downloaded once a day.
- **No price known:** the model counts as $0, and the dashboard says so.
- **Copies count once:** forked, resumed and imported sessions repeat old requests.
- **omp accounts** come from the login id on each request.
- **Codex accounts** come from the account id in the log. Older logs have none and show as `unknown account`.
- **Claude Code** logs name no account. tokenburn notes which login is in use each time it runs. Use from before the first note goes to the first login it saw.
- **History stays** when a tool deletes an old log. Rows that a tool deletes inside its own database are lost.

Usage data stays in `data/` on your computer. The server answers only this computer.

## Adding a tool or plan

Add one file. It is picked up by itself.

- A tool: a file in `readers/` with a `READERS` list. The contract is in [readers/common.py](readers/common.py).
- A plan: a file in `limits/` with a `SOURCES` list. The contract is in [limits/common.py](limits/common.py).

Then run the checks:

```sh
python3 -m unittest discover -s tests -t .
uvx ruff check .
```

## Licence

[MIT](LICENSE). Many log and limit formats come from other MIT projects, listed in [CREDITS.md](CREDITS.md).
