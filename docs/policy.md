# Review policy (module 7)

`make policy` (about 5 minutes, after `make models`) writes `reports/policy/policy.md`, two charts and
`data/marts/policy/reasons.parquet`. The method was written into `ANALYSIS_PLAN.md` before the run. It
changes no model, list or capacity.

## What must a missed failure cost?

Reviews near the end of the 2% list (ranks 1.5% to 2.5%) pay off if a missed failure costs more than this many
reviews, supposing that a review in time avoids the whole cost:

| | 2015-2022 | 2023-2024 |
|---|---|---|
| Every review of a failing company counts | 9 (7 to 11) | 5 (4 to 7) |
| Each failure counts once | 30 (23 to 41) | 11 (8 to 16) |

- **Why two answers.** The project plan's formula, 1/(f x p), counts every review whose company then fails. The same
  company is often listed on several dates, or ranked higher on another date. Only 46 of the 1,364 last reviews found a
  failure that a shorter list misses. Which answer fits depends on whether a second look at a company still helps.
  The stricter one, 30, is the safer one to quote.
- **The whole list** needs less: 11 reviews (10 to 12) per failure caught, counting each failure once.
- **If a review avoids only part of the cost, divide by that part.** At half, 30 becomes 59; at a tenth, 297.
- **Longer lists cost more per failure.** Counting once, the last reviews need 9 at 0.5%, 18 at 1%, 30 at 2%, 38 at 3%, 79 at
  5% and 145 at 10%.
- **As a loan size.** If a lender loses 70% of a loan when the borrower fails, the last reviews pay off for loans above 42
  times the cost of a review (33 to 59), counting each failure once. The 70% is a 1977 estimate. The project has no data
  on what a review costs.

## Is it stable?

- Counting every review, the break-even runs from 7 to 17 over the years. Counting once, each year has only 3 to 10
  failures to go on, so the yearly and industry figures are too uncertain to compare.
- 2023-2024 looks cheaper than 2015-2022, although the model caught a smaller share of failures then. More of the
  companies ranked just around 2% failed. These numbers come from the stored final-test scores and choose nothing.

## Should a reviewed company rest? Yes, for one date

The main list reviews the same names again and again: 2,703 reviews in 2015-2022 cover 838 companies. Here a reviewed
company is skipped for a while and the next one takes its place. Scores and the number of reviews stay the same.

| 2015-2022, 521 failures (`reports/policy/rest.md`) | Failures caught | Against the main list | Failures reviewed in their last 180 days |
|---|---|---|---|
| No rest | 48.8% | | 228 |
| Skip one date | 55.3% | +6.5 (3.9 to 9.1) | 240 |
| Skip three dates (once a year) | 59.7% | +10.9 (7.6 to 14.4) | 163 |

Skipping one date was picked after seeing these results, so it was tested once on dates never scored before, under a pass
rule written first (`reports/policy/confirm.md`):

| April 2025 to August 2026, 67 failures | Failures caught | Against the main list | Failures reviewed in their last 180 days |
|---|---|---|---|
| No rest | 41.8% (28) | | 28 |
| Skip one date | 47.8% (32) | +6.0 (1.3 to 12.3) | 30 |

- **It passed, so skipping one date is the recommended policy.** The results of module 6 stay those of the main list.
- **The evidence on new dates is thin:** four companies more and none fewer. An exact sign test, added afterwards, gives p = 0.125.
  The gain is about the same size as in 2015-2022.
- Failures are known to 30 September 2026, so the last four dates have unfinished windows. That is the same for both lists.
- The measure gives nothing for a second look, so the test cannot say what is lost by skipping one.
- Skipping three dates gained +13.6 points in 2015-2018 but only +3.1 (-3.0 to 9.2) in 2019-2022, and was not tested further.
- The 2025-2026 scores have now been used and may not choose anything else.

## Other results, 2015-2022

- **Extra list for companies under $10m of assets:** 475 more reviews catch 21 more failures, so 23 reviews (15 to 37) per
  failure. That is no worse than the last reviews of the main list.
- **Ranking by risk times total liabilities** reaches 92% of failed companies' liabilities instead of 63%, but catches 30% of
  failures instead of 49%. It suits a team that cares about the size of the loss. Liabilities are not losses.
- **Warning time:** the median is 238 days at 2%. A quarter of caught failures had less than 117 days.

## Reasons for each name

Every company on the 2015-2022 lists has the three groups of inputs that raise its score most, and its place among
its industry one year earlier on four ratios. The refit gave the stored scores (largest gap 0.0000001).

- **Against the model's average, the reasons look alike:** size, price fall and price level are the top three for 52%
  of listings.
- **Against the other companies on the list,** they say what sets a company apart. The most common set covers 12.5%.
- **Red flags on file** are listed as facts; 61% of listings have at least one.
- They explain the model's score, not why a company fails.
- There are none for 2023-2024, which would need the final-test model to be fitted again.
