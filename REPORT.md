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

These figures rest on labels that no person has checked yet. See "Limits".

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

| Model | Raw JSON | Readable values |
|---|---|---|
| Jev 1.16 | 84.0% | 97.4% |
| Gemini Decision 2 | 90.9% | 97.0% |
| Nemotron 3.5 Decision 8B | 79.9% | 88.5% |
| GPT-6 Luna Decisions | 74.3% | 84.2% |

- **Other combinations:** yes. All 32 formats with readable values (97.2% or more) beat all 32 without them (85.2% or less).
- **Other thresholds:** yes. Every readable format beats raw JSON at each threshold from 0.05 to 0.95. Tuning the threshold on the development set changed no format by more than 2.3 points.

## Baselines

- **Code check:** comparing dates and times in code gives no false alarms, and gets 98.7% of the supported drafts and time errors right. Jev gets 98.5% of them with its best format. The code can't see any other kind of error.
- **LLM judge:** GPT-6.2 Sol ran only on the development set. On raw JSON it got 94.8% of 520 cases right, where Jev got 83.3%. It costs about 100 times as much per call and takes about four times as long. With the best format, the two are level on an 80-case subset (98.8% and 100%).

## Limits

- **Nobody has checked the labels yet.** Two people need to annotate the 181 cases in `data/annotation/`. Until then, label noise and Cohen's kappa are unknown.
- **Some labels are debatable.** Snoozed Intercom conversations also count as open, and an empty list of slots is labelled "fully booked". Without those 9 pairs, raw JSON gets 84.2% and the best format 99.0%, so the conclusion stands.
- **The mocks aren't live data.** Their structure follows published API specs, but the values are made up.
- **The errors are controlled.** Each hallucinated draft has one planted error of six types, in roughly equal numbers. Real mistakes have a different mix, so the size of the gain won't carry over directly. A sixth of the hallucinations are wrong weekdays, which favors formats that print the weekday.
- **The replies are stilted.** A model wrote them around fixed placeholders.
- **Few cases have long time ranges.** The test set has one action that lists busy times.

## Deviations from the plan

[ANALYSIS_PLAN.md](ANALYSIS_PLAN.md) was committed before the test run. The account's credit then ran low, and two things changed before any test score was read:

- The three other decision models ran on two formats of the test set instead of eight. All eight ran on the development set.
- The LLM judge didn't run on the test set.

The check without debatable labels was added after the results were known.

## Files

- [results/test/RESULTS.md](results/test/RESULTS.md): every table, including breakdowns by app, action, error type, and wrapper
- `results/test/formats.csv`: all 64 formats
- `results/calls/`: one line for each model call. The study cost $9.42.
