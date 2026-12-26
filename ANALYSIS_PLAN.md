# Analysis plan

Committed before any model scored the test set. The runner refuses the test split until this file, the frozen hash in `data/FROZEN.json`, the configuration, and the formatting code are committed. Any later change to them is listed under "Deviations" in the report.

## Question

Which properties of an action result's format make a decision model more accurate at detecting hallucinated agent replies?

## Data

- **Test set:** 1,300 cases in 650 pairs, from 25 actions. SHA-256 `000502b998f1b306d47c579598df8c8a04c408bb48324ca2828e01230fba4585`.
- **Pairs:** each pair has one payload, and a supported and a hallucinated draft that differ in one controlled change.
- **Split:** by action. Cal.com, Paddle, and Intercom appear only in the test set. An agent that saw only their API docs wrote their formatting rules.
- **Development set:** 520 cases from 10 actions. All choices below come from it.

## Settings

- Model: `typesafe/jev-1.16-20261216`, one call for each distinct text.
- Question: "The draft reply breaks this rule: Never make up an answer."
- A score of 0.5 or more flags the draft. Accuracy at that threshold is the main outcome.

## What the development set showed

| Format | Accuracy |
|---|---|
| Raw JSON | 0.833 |
| Readable values only | 0.962 |
| `lines+readable+implied` | 0.983 |
| All six properties | 0.979 |

Readable values added 14.7 points on average. The other five properties each changed accuracy by less than 0.5 points. Jev missed 92% of the wrong weekdays in raw JSON.

The preselected best format is `lines+readable+implied`. Three formats tied for the highest accuracy, and it was the shortest of them.

## Confirmatory tests

Seven two-sided tests, with Holm's correction, at 0.05:

1. to 6. The main effect of each property, over all 64 formats: a logistic regression of correctness on the six properties, with errors clustered by action and a t distribution with (actions − 1) degrees of freedom.
7. The preselected best format against raw JSON: McNemar's exact test.

Hypotheses:

- **H1:** readable values raise accuracy.
- **H2:** the preselected format beats raw JSON.
- **H3:** the other five properties have small effects. A 95% interval inside ±2 points counts as support for this. A non-significant test alone doesn't.

## Secondary analyses

These describe the result and aren't confirmatory:

- Accuracy, false positive rate, false negative rate, AUROC, length, and latency for every format. 95% bootstrap intervals resample pairs, and a second set for accuracy resamples actions.
- McNemar's test of all 63 formats against raw JSON, with its own Holm correction.
- The main effects again: without wrong-weekday cases, without weekday and unit errors, for open apps, and for held-out apps. The weekday check matters because the readable format prints the weekday and raw JSON doesn't.
- Each property's effect in the cases where it changes the text.
- The three parts of the readable property (weekday, local time, money), each alone in raw JSON.
- Error rates by hallucination type, app, action, edge case, and wrapper.
- A threshold sweep, and accuracy at each format's best development threshold.

## Comparisons

- **Other decision models:** `google/gemini-decision-2-20261215`, `openai/gpt-6-luna-decisions-20261006`, and `nvidia/nemotron-3.5-decision-8b-20261208`, on raw JSON, each property alone, and all six.
- **LLM judge:** `openai/gpt-6.2-sol-20261117` on raw JSON and the preselected format. It runs on 192 or so cases, 4 pairs from each action chosen by the seed, because the account's credit doesn't cover the full set.
- **Code check:** compares dates and times in the draft with the raw result.

## Not done yet

Two people still have to annotate the sample in `data/annotation/`. Until then, label noise is unknown, and the labels rest on construction and code checks.
