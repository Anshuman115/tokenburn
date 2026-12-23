# tokenburn

A local dashboard for token use and cost across omp, Claude Code and Codex, split by CLI, provider, account, model, repo, session and time.

```sh
python3 serve.py        # opens http://localhost:4777
```

Needs Python 3.14 or later. There is nothing to install.

## Using it

- Drag across the bars to zoom in. Click one bar to open that period.
- Drag the window or its handles on the small history strip to move the range.
- Click any name, flow node, weekday or hour to filter by it. Click again to remove it.
- Click a flow heading (CLI, Provider, Account, Model, Repo) to pick several values.
- The browser Back button undoes any change, and every view has its own link.

## Where the numbers come from

- `collect.py` reads the session logs in `~/.omp/agent/sessions`, `~/.claude/projects` and `~/.codex`. Requests copied into forked sessions count once.
- Cost is what the tokens would cost at API prices. It is not your subscription bill. omp records its own cost; Claude Code, Codex and omp requests logged without a cost use `prices.json`. OpenAI prompts over 272,000 tokens use its long-prompt rate. Models with no price count as $0.
- omp accounts come from the credential id on each request, then from the session's account marker.
- Codex accounts come from the account id in newer logs. Older logs have none and show as `unknown account`.
- Claude Code logs do not name the account per request, so all of its use goes to the current Claude Code login.

Everything stays on this machine. The server only accepts local requests, and `data/` is ignored by git because it holds session titles.
