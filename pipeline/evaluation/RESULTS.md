# Accuracy results

Target: at least 90% on direction and value. Run again whenever the prompt or model changes.

## 2026-12-15: gpt-6-luna, effort low, first prompt

76 articles (59 forecasts, 17 look-alikes). **Target reached.**
"Check" articles were not used when reviewing mistakes or trying prompt changes. They were read
when labelling, before the prompt was written, so this is not a fully blind test.

| Field | All | Tune (48) | Check (28) |
|---|---|---|---|
| Is it a forecast? | 100% (76/76) | 100% | 100% |
| Date it takes effect | 100% (59/59) | 100% | 100% |
| Direction | 98% (156/160) | 98% | 97% |
| Value in cents | 96% (151/157) | 96% | 97% |
| Who made the forecast | 96% (76/79) | 96% | 97% |
| All stations or low-cost | 100% (79/79) | 100% | 100% |
| Before or after the tax change | 94% (74/79) | 96% | 90% |
| Expected price | 100% (81/81) | 100% | 100% |
| No invented or extra figures | 95% (62/65) | 93% | 100% |

- All direction and value mistakes are in two articles. Executive Digest, 23 November: the low-cost
  and general figures were merged into one range. Jornal Económico, 16 October: only the after-tax
  forecast was kept and the before-tax one was missed.
- The weakest field is before or after the tax change, mostly "unknown" where the label says "no".
- A prompt change meant to fix the merged range did not fix it and made one ordinary article look
  like a forecast, so it was undone. Results can vary a little from one wording to another.
- All testing that day cost about $0.03.
