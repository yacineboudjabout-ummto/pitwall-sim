# Contributing

Bug reports, corrections of race data and better sources are as welcome as code.

## Set up

You need [uv](https://docs.astral.sh/uv/), Node 22 and [pnpm](https://pnpm.io).

```bash
uv sync --all-extras
(cd frontend && pnpm install && pnpm build)
uvx pre-commit install
```

## Before a pull request

```bash
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest
(cd frontend && pnpm typecheck && pnpm lint && pnpm format:check && pnpm test:e2e)
```

The end-to-end tests need a browser once: `pnpm exec playwright install chromium`.

After a change to the API, run `uv run python scripts/export_openapi.py` and `pnpm types`.

## What a change must respect

- **No invented data.** Every published number comes from a command in this repository. A poor result
  is published and explained.
- **No knowledge of the future.** `fit` functions take a `TrainingView`, never raw tables
  ([ADR 0004](docs/adr/0004-leakage-guard-in-the-type-system.md)). Say what a decision can see
  ([ADR 0005](docs/adr/0005-common-random-numbers-and-no-foresight.md)).
- **No tuning on the backtest.** Choose with `scripts/compare_models.py`, then run the backtest once.
- **Facts have a source.** Add the address and the date to [SOURCES](docs/SOURCES.md), also for what
  you could not verify.
- **Tests never use the network.** Adapter tests use hand-made responses.
- The compiled race loop and `tests/unit/reference_engine.py` change together.
- No downloaded race data, secrets, or logos and fonts of Formula 1, the FIA or a team.

Commits follow [Conventional Commits](https://www.conventionalcommits.org). A decision that is hard
to reverse gets a short record in `docs/adr/`.
