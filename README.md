# agents

A growing collection of purpose-built AI agents. Each agent lives in its own directory with its own scope, config, and runtime — no shared cruft, no forced patterns.

## Agents

| Agent | What it does |
|-------|-------------|
| [ipo-agent](./ipo-agent/) | Scrapes SEC filings and Indian IPO sources, scores upcoming IPOs, and sends daily email briefs. |

...more coming.

## Why one repo?

Shared conventions, single `git log`, atomic cross-agent changes. Adding a new agent is just `mkdir` and a PR. No repo sprawl.

## Adding an agent

```
agents/
  your-agent/
    README.md
    ...
```

Drop a one-liner in the table above, open a PR.

## License

MIT
