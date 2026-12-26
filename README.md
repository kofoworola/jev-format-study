# Action-result format study

This repository holds the harness and dataset for an experiment with one question: which properties of an action result's format make a decision model more accurate at detecting hallucinated agent replies? It is for researchers who want to inspect, repeat, or extend the experiment.

An AI agent runs an action, such as listing a customer's invoices, and drafts a reply from the result. A decision model then scores whether the draft says something that the result doesn't support. The study shows the model the same result in different formats and compares its accuracy. It doesn't depend on any one agent framework or integration platform.

**Status:** the configuration and the mock action results are in place. The labelled cases, the runner, and the results are not here yet.

## Format properties

The study turns each of these six properties on or off, and compares every valid combination with raw JSON:

| Property | Off | On |
|---|---|---|
| Envelope | Wrapper and noise keys kept | Removed |
| Structure | JSON | Plain lines |
| Values | Raw | Datetimes with weekday and timezone, amounts as money |
| Time ranges | As returned | Split by day |
| Implied facts | Left implied | Stated, such as free times worked out from busy times |
| Enumeration | Ranges | Individual times |

## Set up the project

You need [uv](https://docs.astral.sh/uv/). To run the experiment itself, you also need an [OpenRouter](https://openrouter.ai/) API key. The tests don't need one.

1. From the repository root, install the dependencies:

   ```bash
   uv sync
   ```

2. If you don't have a `.env` file, create one from the template, then add your key to it. Git ignores this file.

   ```bash
   cp -n .env.example .env
   ```

3. Check the configuration. The script prints the pinned models and says whether the key is set, without showing it.

   ```bash
   uv run python scripts/check_config.py
   ```

4. Run the tests:

   ```bash
   uv run pytest
   ```

## Costs

Scripts that call outside services do a dry run on at most five cases by default, and call nothing. To make real calls, which can cost money, add `--live`.

## Rebuild the fixtures

The fixtures are already in the repository, so you only need this after you change an action. These two commands download about 40 MB of public API specs, and need no API key.

1. Extract the response structure of each action:

   ```bash
   uv run python scripts/build_schemas.py
   ```

   If a provider has changed its spec, the script stops and prints the new SHA-256. After you review the change, update `config/specs.yaml`.

2. Write the fixtures. The script writes nothing if a fixture doesn't match its published structure.

   ```bash
   uv run python scripts/build_fixtures.py
   ```

## Repository layout

| Path | Contents |
|---|---|
| `config/study.yaml` | Models, seed, timezone, threshold, dataset size, and runner limits |
| `config/actions.yaml` | The mocked actions, and which apps are held out |
| `config/specs.yaml` | The published API specs that the mocks follow |
| `schemas/` | The response structure of each action, extracted from those specs |
| `fixtures/` | Mock action results, built from each app's published API documentation |
| `data/` | Labelled cases, splits, and annotation files |
| `results/` | Call logs, tables, and figures |
| `src/jevfmt/` | The harness |
| `scripts/` | Commands to run |
| `tests/` | Unit tests |

## Reproducibility

- **Models** are pinned to dated snapshots. The configuration rejects undated model IDs.
- **Random choices** each get their own seed, derived from `master_seed` and the name of the choice. Adding a fixture doesn't change the others.
- **Dependencies** are pinned in `uv.lock`.

## License

The code is under the [MIT License](LICENSE). The contents of `fixtures/`, `data/`, and `results/` are under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
