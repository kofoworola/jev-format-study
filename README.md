# Action-result format study

This repository holds the harness and dataset for an experiment with one question: which properties of an action result's format make a decision model more accurate at detecting hallucinated agent replies? It is for researchers who want to inspect, repeat, or extend the experiment.

An AI agent runs an action, such as listing a customer's invoices, and drafts a reply from the result. A decision model then scores whether the draft says something that the result doesn't support. The study shows the model the same result in different formats and compares its accuracy. It doesn't depend on any one agent framework or integration platform.

**Result:** writing dates, times, and money the way a person would raised Jev's accuracy from 84.0% to 97.4% on 1,300 test cases. No other property changed it by more than a point. [REPORT.md](REPORT.md) has the details and the limits.

**Status:** complete. One author has checked a sample of the labels, and a second person still has to.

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

   The tests that check HubSpot's results against its schemas need files that this repository can't include. To run those too, first build the files. This downloads HubSpot's specs from GitHub, and needs no API key.

   ```bash
   uv run python scripts/build_schemas.py --app hubspot
   ```

## Costs

Scripts that call outside services do a dry run on at most five cases by default, and call nothing. To make real calls, which can cost money, add `--live`.

## Repeat the analysis

Every model score is in the repository, so this needs no API key and costs nothing. To rebuild the tables and figures in `results/test/`, run:

```bash
uv run python scripts/analyze.py --split test
```

## Check the labels

One person is enough to estimate how many labels are wrong. Measuring how well people agree needs at least two. Each person works alone, and doesn't look at the dataset or discuss cases until everyone has finished.

To share the page with others, first install [ngrok](https://ngrok.com/download) and sign in to it.

1. Optional: to see what each field of a result means, download the descriptions. They come from the providers' API specs. If `COMPOSIO_API_KEY` is set, Composio's schemas fill the gaps.

   ```bash
   uv run python scripts/build_field_docs.py
   ```

2. Open the review page:

   ```bash
   uv run python scripts/annotation.py review
   ```

   Your own page opens in the browser, and the command prints an invite link for others. The links work only while the command runs. To keep the page on your computer, add `--local`.

3. Share the invite link. Each person enters the name to credit, and gets a file of their own in `data/annotation/`. The names are in `data/annotation/annotators.json`.

   Without an ngrok domain of your own, the address can change each time you start the command. The command prints a new personal link for each person, so send them theirs. If you have a domain, add `--url https://your-domain` to keep the links the same.

4. For each of the 181 cases, choose **Supported** if every claim in the reply follows from the result, and **Made up** if any claim doesn't. The page has a guide. Each answer is saved right away, so you can stop and continue later.
5. Compare the answers with the labels. Anyone who hasn't finished is left out:

   ```bash
   uv run python scripts/annotation.py score
   ```

6. Compare the answers with the models' decisions. For someone other than the first person, add `--who` and the letter in their file name:

   ```bash
   uv run python scripts/label_check.py
   ```

## Score the cases again

Without `--live`, the runner prints a sample and calls nothing. With it, the runner skips the calls that are already logged, and stops at the budget in `config/study.yaml`.

```bash
uv run python scripts/run_models.py --split test --live
```

To run another model, add `--model`. The three comparison models used `--formats compared`. The judge used `--pairs-per-action 4 --formats raw,lines+readable+implied`.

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
| `schemas/` | The response structure of each action, extracted from those specs. HubSpot's aren't included |
| `licenses/` | The licenses of the providers' material |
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

- **Code:** the [MIT License](LICENSE).
- **`fixtures/`, `data/`, and `results/`:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), except for the parts that come from an API provider.
- **`schemas/`, and the parts that come from an API provider:** the provider's own terms. Neither license above covers them. [THIRD_PARTY.md](THIRD_PARTY.md) lists each provider.
