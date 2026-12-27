# Which action-result formats help a decision model catch made-up replies?

## Result

**Write dates, times, and money the way a person would.** On 1,300 test cases, that one change raised Jev's accuracy from 84.0% to 97.4%. No other property changed it by more than a point.

| Format | Accuracy (95% interval) | False alarms | Missed hallucinations | Mean length |
|---|---|---|---|---|
| Raw JSON | 84.0% (82.1–85.8) | 7.1% | 24.9% | 3,915 characters |
| Readable values only | 97.4% (96.4–98.3) | 2.8% | 2.5% | 4,023 |
| Best on development: lines, readable, implied facts | 98.6% (97.9–99.2) | 0.9% | 1.8% | 4,075 |
| All six properties | 98.6% (97.9–99.2) | 0.6% | 2.2% | 1,983 |

"All six" is as accurate as the best format at about half the length. Each call costs 43% less than with raw JSON.

One of the authors checked a sample of 181 labels. The source data contradicts none of them, and one is debatable. See "Do the labels hold up?".

## The six properties

![Change in accuracy from each property](results/test/fig1_main_effects.png)

| Property | Change in accuracy, in points (95% interval) | p after Holm |
|---|---|---|
| Readable values | **+13.8** (+11.7 to +16.0) | 1.4e-09 |
| Implied facts stated | +0.7 (+0.2 to +1.2) | 0.074 |
| Ranges split by day | +0.2 (−0.0 to +0.7) | 1.0 |
| Ranges listed as single times | +0.1 (−0.2 to +0.6) | 1.0 |
| Lines instead of JSON | +0.1 (−0.3 to +0.6) | 1.0 |
| Wrapper and noise removed | −0.2 (−0.5 to +0.2) | 1.0 |

- **H1, readable values help:** confirmed.
- **H2, the preselected format beats raw JSON:** confirmed. It was right in 194 cases where raw JSON was wrong, and wrong in 4 where raw JSON was right (McNemar, p = 2.2e-51 after Holm).
- **H3, the other five have small effects:** supported. All five intervals lie within ±2 points.

These are averages over all cases. Splitting ranges changed the text in only 86 cases. There the estimate is +3.1 points, but the interval runs from −0.3 to +10.0, so the study can't settle whether it helps on calendar ranges.

## Why readable values help

![Parts of the readable property](results/test/fig5_ablation.png)

- **Weekdays:** raw JSON doesn't print them, and Jev missed 80% of the wrong weekdays in it. With readable values, it missed 3%.
- **Time zones:** Jev missed 77% of the times that were given in UTC instead of London time. With readable values, it missed 15%.
- **Money:** writing 4900 as £49.00 made almost no difference by itself (84.2%).

The gain isn't only about weekdays. Without the wrong-weekday cases, readable values still add 7.3 points (+5.0 to +10.0). Without weekday and unit errors, they add 5.0 (+3.0 to +7.3).

## Does it hold elsewhere?

- **Apps that weren't used in development:** yes. In Cal.com, Paddle, and Intercom, readable values add 14.8 points (+10.0 to +19.6). An agent that saw only the API docs wrote their formatting rules.
- **Other decision models:** yes, for all three.

| Model | Raw JSON | Readable values | All six |
|---|---|---|---|
| Jev 1.16 | 84.0% | 97.4% | 98.6% |
| Gemini Decision 2 | 90.9% | 97.0% | 98.0% |
| Nemotron 3.5 Decision 8B | 79.9% | 88.5% | 91.5% |
| GPT-6 Luna Decisions | 74.3% | 84.2% | 85.6% |

In the three other models, each of the other five properties alone moved accuracy by 2 points or less, up or down.

- **Other combinations:** yes. All 32 formats with readable values (97.2% or more) beat all 32 without them (85.2% or less).
- **Other thresholds:** yes. Every readable format beats raw JSON at each threshold from 0.05 to 0.95. Tuning the threshold on the development set changed no format by more than 2.3 points.

## Baselines

- **Code check:** comparing dates and times in code gives no false alarms, and gets 98.7% of the supported drafts and time errors right. Jev gets 98.5% of them with its best format. The code can't see any other kind of error.
- **LLM judge:** on 200 test cases, GPT-6.2 Sol got 96.0% right with raw JSON, where Jev got 84.5% (McNemar, p = 3e-05, exploratory). With the best format, the sample shows no clear difference: 98.5% for the judge and 97.5% for Jev (p = 0.69). The judge costs about 90 times as much per call and takes about four times as long.

## Do the labels hold up?

One of the authors judged 181 cases on a page that shows only the reply and its source data. The cases are a random 10% sample, drawn in proportion from both splits, the supported replies, and each type of hallucination (129 test cases, 52 development cases).

- **Labels that the source data contradicts:** none of 181 (95% interval 0% to 2.1%).
- **Debatable labels:** 1 of 181 (0.6%, 95% interval 0.1% to 3.1%).
- **How that was reached:** the initial assessment matched 168 labels (92.8%). The other 13 were re-examined against the source data. The author then agreed with 10 of those labels and still differed on 3, which the source data decides:

| Case | Reply | Label | Author | Source data | Result |
|---|---|---|---|---|---|
| 36 | The conversation is open, and the customer asked for Wednesday | Supported | Made up | `state` is `open`, and the customer wrote "Wednesday would be best" | Label correct |
| 73 | The latest refund was made on Sunday 28 June | Made up | Supported | `created` is Monday 28 June 2027, 20:38 in London | Label correct |
| 100 | "Please bring a photo ID for reception" | Made up | Supported | Nothing mentions an ID, but this is an instruction and not a statement of fact | Debatable |

The same instruction appears in 7 of the 910 pairs, 4 of them in the test set. Without those 4 pairs, raw JSON still gets 84.0% and the best format 98.7%.

The initial assessment by type of reply:

| Type of reply | Author matched the label |
|---|---|
| Supported | 89 of 91 |
| Unit error | 17 of 17 |
| Out of range | 6 of 6 |
| Contradicted status | 15 of 16 |
| Wrong value | 15 of 17 |
| Wrong weekday | 14 of 17 |
| Invented detail | 12 of 17 |

The main result doesn't depend on the labels. With the author's initial answers in their place, every model still does better with readable values than with raw JSON:

| Model | Raw JSON | Readable values | All six |
|---|---|---|---|
| Jev 1.16 | 79.0% | 90.6% | 91.7% |
| Gemini Decision 2 | 85.1% | 90.6% | 92.3% |
| Nemotron 3.5 Decision 8B | 77.9% | 87.8% | 85.1% |
| GPT-6 Luna Decisions | 69.1% | 79.0% | 77.3% |

For Jev, readable values fixed 25 cases and broke 4 (McNemar, p = 0.0001), and all six properties fixed 26 and broke 3 (p = 0.00002). These tests are exploratory, and aren't corrected for multiple comparisons.

How the check was run also limits it:

- **The author isn't independent.** Agreement between people (kappa) is unknown until a second person finishes.
- **The blinding wasn't complete.** Interim totals were seen three times: the number of answers that differed from the labels, and how often each model matched the answers. They didn't show which cases differed. The guide on the review page was also extended during the work.
- **Some answers were rechecked.** The five cases about commit and file counts were rechecked before the first scoring. Case 72, a wrong weekday, was corrected from supported to made up after it, and counts as corrected in the initial assessment. With its first answer, 167 of 181 match (92.3%), and every model still does better with readable values.
- **No case was repeated**, so the author's consistency wasn't measured.

## Limits

- **One person has checked the labels.** That person is an author, and saw 10% of the cases. See "Do the labels hold up?".
- **Some labels are debatable.** Snoozed Intercom conversations also count as open, and an empty list of slots is labelled "fully booked". Without those 9 pairs, raw JSON gets 84.2% and the best format 99.0%, so the conclusion stands.
- **The mocks aren't live data.** Their structure follows published API specs, but the values are made up.
- **The errors are controlled.** Each hallucinated draft has one planted error of six types, in roughly equal numbers. Real mistakes have a different mix, so the size of the gain won't carry over directly. A sixth of the hallucinations are wrong weekdays, which favors formats that print the weekday.
- **The replies are stilted.** A model wrote them around fixed placeholders.
- **Few cases have long time ranges.** The test set has one action that lists busy times.

## Deviations from the plan

[ANALYSIS_PLAN.md](ANALYSIS_PLAN.md) was committed before the test run. All the planned comparisons have run, but not in one go:

- The account's credit ran low during the first test run. The LLM judge and six of the eight formats for the three other decision models ran later, after the first test results had been read. Their cases, formats, models, and threshold are the ones in the plan.
- For the later runs, `budget_usd` in `config/study.yaml` went from 12 to 14. No other setting changed.
- `scripts/analyze.py` changed after the first test run, to handle the missing runs and then to include them. Jev's results didn't change.

One author has checked the sample of labels, instead of two people. Volunteers can also check it, but none has finished. They join through a shared link and are credited by name. With three or more people, agreement is Fleiss' kappa instead of Cohen's, and a label counts as wrong if more than half disagree with it. The check without debatable labels was added after the results were known.

## Files

- [results/test/RESULTS.md](results/test/RESULTS.md): every table, including breakdowns by app, action, error type, and wrapper
- `results/test/formats.csv`: all 64 formats
- `results/label_check/`: the author's answers compared with the labels and the models
- `results/calls/`: one line for each model call. The study cost $12.06.
