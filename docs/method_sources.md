# Where the methods come from

Every formula or data treatment needs a published source, or is marked as having none.
**Read**: the passage itself was checked. **Abstract**: only the abstract. **Secondary**: only
someone else's description. Read the original before citing anything not marked "read".

## Agreed

| Choice | Source and what it says |
|---|---|
| Total liabilities, when not reported = total - equity (including noncontrolling interest) - temporary equity | XBRL US rule [DQC_0004](https://xbrl.us/data-rule/dqc_0004/) (read). [Regulation S-X 5-02.27](https://www.law.cornell.edu/cfr/text/17/210.5-02) (read): redeemable preferred stock may not be included in stockholders' equity. Summing temporary equity from its two parts, where the total is untagged, is our step |
| Clip at the 1st and 99th percentiles of the training period | [Xu 2014](https://mpra.ub.uni-muenchen.de/55024/) (read), citing Shumway 2001 and Chava and Jarrow 2004; clipping at the 5th percentile cut out-of-sample AUC from 0.788 to 0.762. [Campbell, Hilscher and Szilagyi](https://www.bundesbank.de/resource/blob/703248/7a1c1d57d354ab30a48094f7d3784770/mL/2005-09-12-dkp-27-data.pdf) ("CHS", read) use 5/95. Bounds from the estimation sample only: [UCLouvain thesis](https://thesis.dial.uclouvain.be/bitstreams/959474d6-21b3-4f46-bd02-48bf7f0bc53a/download) (read in part) |
| Missing value, step 1: the company's own last filed value | Xu 2014 (read) |
| Missing value, step 2: median of all companies, plus a flag | [Gu, Kelly and Xiu 2020](https://www.aqr.com/-/media/AQR/Documents/Journal-Articles/Empirical-Asset-Pricing-in-Machine-Learning.pdf) (read) for the median. [Josse et al.](https://arxiv.org/abs/1902.06931) and [Le Morvan and Varoquaux](https://arxiv.org/abs/2407.19804) (read in part) for the flag. [Chen and McCoy 2024](https://arxiv.org/abs/2207.13071) (read in part): complex fills add little. In CHS a flag for missing volatility was not significant |
| Missing debt = total liabilities x the median debt share | CHS, footnote 12 (read). Their debt is short-term plus half of long-term debt |
| Leases: keep reported figures, state the 2019 break as a limitation | Published work adds leases to the older years ([Neuenschwander](https://jo.aabri.com/manuscripts/213385.pdf), read in part). That needs future rent, which our data does not contain |
| Industry groups in the model, not ranks within industry | [Chava and Jarrow 2004](https://ideas.repec.org/a/oup/revfin/v8y2004i4p537-569..html) (abstract): groups change intercept and slopes. [Heba and Chlebus 2020](https://www.wne.uw.edu.pl/files/6515/9964/0611/WNE_WP336.pdf) (read in part): raw ratios did slightly better than industry deciles |
| Log total assets for size, in both models | Ohlson 1980 ([secondary](https://en.wikipedia.org/wiki/Ohlson_O-score)) divides by a price index first. Leaving the index out shifts every company equally on a given date, so it cannot change who is in the top 2% |
| Former SPACs: changes over time only from filings after the merger | [Deloitte on reverse recapitalizations](https://dart.deloitte.com/USDART/home/publications/deloitte/additional-deloitte-guidance/roadmap-initial-public-offerings/appendix-d-spac-considerations/d-5-financial-statement-presentation-for) (secondary, search summary): after the merger the statements continue the operating company, not the shell |

## Agreed after the second round of research

| Choice | Source and what it says |
|---|---|
| Main label bankruptcy or default; forced delisting added as a second label | CHS (read) use bankruptcy alone, and a broader failure measure of bankruptcy, delisting or default rating. [Duffie, Saita and Wang 2007](https://web.stanford.edu/~duffie/ddkw.pdf) (read in part) count failure to meet listing rules as failure |
| A company that merges or exits keeps label 0 | CHS (read): the indicator is zero if a firm leaves for another reason, such as acquisition. Duffie, Saita and Wang (read in part): ignoring mergers overstates default risk |
| Share of events caught in the riskiest names | Xu 2014 (read) reports the share of bankruptcies captured by risk decile. The 2% capacity is our business assumption |
| Resample whole companies for intervals, same draws for both models | [Cluster bootstrap for AUC](https://pmc.ncbi.nlm.nih.gov/articles/PMC8586066/) (read in part): ignoring repeats makes intervals too narrow. [Petersen 2009](https://academic.oup.com/rfs/article-abstract/22/1/435/1585940) (secondary): cluster by firm |
| No SMOTE or rebalancing | [van den Goorbergh et al. 2022](https://arxiv.org/abs/2202.09101) (abstract): strongly overestimates risk, no better ranking |
| Altman and Ohlson: refit, do not use the published zones | UCLouvain thesis (read in part), 104,367 US firm-years: original coefficients no longer work; refitting helps Z'' and O |
| Red flag, auditor change | [Senteney et al. 2006](https://ideas.repec.org/a/ids/ijaape/v3y2006i4p434-451.html) (abstract): adds to ratios and qualified opinions. One other study found auditor rotation not useful (secondary) |
| Red flag, late filing | [Bartov and Konchitchki 2017](https://faculty.haas.berkeley.edu/yaniv/files/Papers_Publications/SEC-Filings-Regulatory-Deadlines-Capital-Market-Consequences_Bartov-Konchitchki_AH.pdf) (read in part): late filers go on to perform poorly, and Alford et al. 1994 found most were financially distressed |
| Red flag, going-concern opinion in the latest 10-K | [Gutierrez, Krupa, Minutti-Meza and Vulcheva 2020](https://ideas.repec.org/a/spr/reaccs/v25y2020i4d10.1007_s11142-020-09544-x.html) (abstract), US 1996-2015: alone no better than a ratio model, but it adds predictive power to models with ratios, market variables and ratings. [Hopwood, McKeown and Mutchler 1994](https://ideas.repec.org/a/wly/coacre/v10y1994i2p409-431.html) (abstract): auditors' opinions are not worse than models, though neither predicts well. [Saruyama and Xu 2019](https://www.rieti.go.jp/jp/publications/dp/19e001.pdf) (abstract and introduction read), Japan: management's going-concern notes add significant power in predicting bankruptcy |
| LLM reads Item 2.04, checked against human labels | [Cheng, Mayya and Sedoc](https://arxiv.org/abs/2412.14461) (read in part): written guidelines and expert human baselines, agreement measured with Cohen's kappa |
| Last 12 months for flows | [Wall Street Prep](https://wallstreetprep.com/knowledge/last-twelve-months-ltm) (secondary): standard practice; already in the plan |
| Break-even cost of a review | [Elkan 2001](https://ijcai.org/proceedings/2001/133) (secondary): act when probability exceeds a cost ratio. The plan's 1/(f x p) applies the same logic |

## Agreed for the panel (module 4)

| Choice | Source and what it says |
|---|---|
| Carry a company's last value forward for at most 12 months, then leave it missing | [Chen and McCoy 2024](https://arxiv.org/pdf/2207.13071), p. 21 (read): use "the last observed value within the last 12 months", which avoids "using stale information". They then fill with cross-sectional means; we use the median and flag above, fitted in module 6 |
| Trailing twelve months: if the original prior-year year-to-date figure is missing, use the comparative in the 10-Q being used, with a flag | [Regulation S-X 10-01(c)](https://www.law.cornell.edu/cfr/text/17/210.10-01) (read in part): a 10-Q must show year-to-date income and cash flows with the same period of the prior year. It does not say which value to use in the sum; see "Still without a source" |
| If neither figure exists, carry the last valid twelve-month total forward, up to 12 months | Chen and McCoy 2024 (read), as above |

Measured on operating cash flow in 127,916 non-financial 10-Qs for periods in 2014-2024: the
fallback raises the share with a twelve-month total from 81.3% to 88.4%. Where both figures exist,
the total changes by at most 1.3% in 95% of cases. Using the last full year instead gives a
median gap of 24%.

## Used for the models (module 6)

| Choice | Source and what it says |
|---|---|
| Altman Z'' weights 6.56, 3.26, 6.72, 1.05 | [Wikipedia](https://en.wikipedia.org/wiki/Altman_Z-score) (secondary, checked): book equity over total liabilities is the fourth ratio |
| Ohlson O weights and its nine terms | [Wikipedia](https://en.wikipedia.org/wiki/Ohlson_O-score) (secondary, all nine weights checked against our code). It does not say which logarithm; we use the natural log |
| Funds from operations = pretax income plus depreciation and amortisation | No source confirmed. Some versions use operating cash flow instead |
| Survival curves: cumulative incidence with competing exits, not one minus Kaplan-Meier | [Austin, Lee and Fine 2016](https://pmc.ncbi.nlm.nih.gov/articles/PMC4741409) (abstract seen in a search): Kaplan-Meier incidence is biased upward when there are competing events |
| Gradient-boosting settings and one-way effects | No source: fixed in advance as conservative values, never tuned |

## Used for the review policy (module 7)

| Choice | Source and what it says |
|---|---|
| Break-even 1/(f x p) | Elkan 2001, as above (secondary). Taking p from the last reviews on the list, and counting each failure once, are our steps; no source was looked for |
| Reasons: Shapley values for trees, summed within groups of inputs | [Lundberg et al. 2020](https://arxiv.org/abs/1905.04610) (search summary only): exact values for tree models, which add up to the prediction. Our groups are our own choice |
| Loan size: a missed failure costs 70% of the amount lent | Altman, Haldeman and Narayanan 1977, quoted in [Weiss 1996](https://flora.insead.edu/fichiersti_wp/inseadwp1996/96-27.pdf) (passage read; the original not). Their 35 to 1 compares it with a loan not made, not with a review |
| Rest after a review | [Sun et al.](https://arxiv.org/pdf/2609.34473) (read in part): further warnings for the same machine are suppressed for a set time, and dropping that made all four of their tests worse. Another field; the length is ours |
| Reasons against the other listed companies | [Merrick and Taly 2020](https://arxiv.org/abs/1909.08128) (read in part): choose the comparison group on purpose. Subtracting the list's average from tree Shapley values is our simpler version |
| Second list: risk times total liabilities | No source looked for. Liabilities stand in for what creditors could lose |

## Changed because of the research (agreed)

| Before | Now | Why |
|---|---|---|
| Drop companies with no revenue | Keep them; report a run without them | No source found for the rule. [One dissertation](https://repositorio.ucp.pt/bitstreams/7dee3ffc-4d77-407b-a377-f6c987bd4228/download) (secondary) argues zero sales can itself signal distress |
| Drop overlapping ratios by hand | Use the ratios of the published models | Xu 2014 (read) uses a VIF threshold of 10; our highest is 8.9. [Alanis, Chava and Shah 2022](https://arxiv.org/abs/2212.12051) (read in part) list the set: net income, liabilities, working capital, retained earnings, EBIT and sales, each over assets |
| Our own rule for unit errors | [DQC_0192](https://xbrl.us/data-rule/dqc_0192/) (read): a large or accelerated filer with no balance sheet value above $1m has a scale error | Ours stays only to list smaller filers for manual review |

## Ways around the weak spots

| Weak spot | What we do | Evidence |
|---|---|---|
| Chava and Jarrow 2004 is paywalled, and its groups put biotech inside manufacturing | Use the [Fama-French 12 industries](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/det_12_ind_port.html) (read), without Finance. Healthcare, including drugs, is its own group. Agreed | Alanis, Chava and Shah 2022, co-written by Chava and free to read, use them for bankruptcy (read in part). They find industry adds little beyond company ratios |
| Shumway 2001 is paywalled | Cite the same paper for his method | Alanis, Chava and Shah (read in part): "follow Shumway (2001)" and fill gaps with the last available observation |
| Ohlson 1980 is paywalled | Cite the formula as secondary until the original is read through a library | [Zhang and Zheng 2026](https://arxiv.org/abs/2606.05623) (read in part) print the full formula |
| No source for restatements | Keep as a red flag | Palmrose and Scholz 2004: restating core earnings items is linked to later bankruptcy or delisting ([review](https://www.anserpress.org/journal/jea/display/554/jea-00147.pdf), read in part) |
| No source for amended 10-Ks | Keep it, and report each flag separately so it cannot hide behind the others | None found after two searches |
| No study of BF Borgers clients | Compare with the closest earlier case, Arthur Andersen's collapse in 2002 | Blouin, Grein and Rountree 2007: reporting quality did not improve after the forced change (secondary) |
| Too few BF Borgers clients | Stay descriptive. Randomization inference shows how unusual the gap is | Keeping no-revenue companies raises clients from 100 to 114, but detectable effects (11.9 and 10.7 points) still miss the 10-point limit. [MacKinnon and Webb 2018](https://ageconsearch.umn.edu/record/274681/files/qed_wp_1355.pdf) (abstract): with few treated clusters ordinary tests mislead; randomization is promising, though not perfect |
| Company-invented tags | No mapping needed | Measured on 62,823 10-Ks: they hide operating income in 118 and equity in 97 |
| Gaps caused by *standard* tags missing from our lists | Add partners' capital and members' equity to the equity list. Where operating income is absent, use pretax income plus interest expense | Partnerships and LLCs account for most of the equity gaps. The EBIT formula is in the UCLouvain thesis (read in part) |

## Still without a source

- The 20-day tolerance when matching Form AP to a 10-K: a matching rule for rounded dates.
- Original figure first, comparative second, in the trailing-twelve-month sum. No source found that
  chooses between them; the order follows our originals-only rule.
- A filing with a scale error is not used, and the previous filing takes its place. DQC_0192 finds
  the error but does not say what to do next.
- Amended 10-Ks as a distress signal. The project tests this itself.
- PSI drift limits of 0.10 and 0.25 are a convention ([review](https://arxiv.org/abs/2303.01227), secondary). Report PSI without treating them as a test.
- Exit timing: a company exits when no 10-K or 10-Q arrives within 12 months after the next
  one was due, the due date being the last report plus 92 days. The 92 days is our allowance
  for a quarter; the 12 months follows the plan's going-dark definition.
- Merger signal: Form 25 under Rule 12d2-2(a) or an 8-K with Item 2.01 plus 5.01 or 3.01,
  within 90 days of the due date. Our rule; checked by hand on 50 cases (45 right, see
  `docs/labels.md`).
- Late-filing runs reset after a 120-day gap. Our choice, so that one notice a year is not a run.
- Claude reading going-concern excerpts, checked against human labels: same approach as the
  Item 2.04 row above (Cheng, Mayya and Sedoc).
