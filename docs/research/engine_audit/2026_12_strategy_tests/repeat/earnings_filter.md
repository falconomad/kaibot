# earnings_surprise_drift: no_buy_before_report

**Does not pass as a filter.** It stopped 31 buys the book alone made that session (and took 852 candidates off the list in all). Fill: at_1550.

| Mark | With the filter | The book alone | |
|---|---|---|---|
| b2_1x | 0.6463 | 0.7387 | FAILS |
| drawdown_1x | 0.2351 | 0.2321 | FAILS |
| b2_2x | 0.6884 | 0.7153 | FAILS |
| drawdown_2x | 0.2259 | 0.2263 | holds |
| b7 | -7.4342 | -7.0337 | FAILS |

Yearly difference -0.71%, 90% interval -1.65% to 0.15%. The run `bound, exact_dates` looks ahead: a bound, never a result.

| Run | CAGR % | Max drawdown % | Sharpe | Closed positions | Filled at a real 15:50 price | n_trials |
|---|---|---|---|---|---|---|
| book, 1x | 7.49 | 23.21 | 0.55 | 811 | 0.9918 | 0 |
| filter, 1x | 6.72 | 23.51 | 0.5 | 808 | 0.9924 | 1 |
| book, 2x | 7.3 | 22.63 | 0.54 | 813 | 0.9922 | 0 |
| filter, 2x | 7.07 | 22.59 | 0.52 | 808 | 0.9913 | 0 |
| book, 3x | 6.36 | 24.73 | 0.48 | 819 | 0.9904 | 0 |
| filter, 3x | 7.13 | 22.08 | 0.53 | 807 | 0.9918 | 0 |
| book, 0x | 7.61 | 21.89 | 0.56 | 813 | 0.9919 | 0 |
| filter, 0x | 7.78 | 22.34 | 0.57 | 812 | 0.9924 | 0 |
| book, start5 | 7.34 | 20.26 | 0.54 | 813 | 0.993 | 0 |
| filter, start5 | 7.47 | 21.71 | 0.55 | 813 | 0.9933 | 0 |
| book, start10 | 7.31 | 23.22 | 0.54 | 812 | 0.9921 | 0 |
| filter, start10 | 7.56 | 22.64 | 0.55 | 805 | 0.9932 | 0 |
| book, start15 | 7.47 | 22.94 | 0.55 | 814 | 0.993 | 0 |
| filter, start15 | 7.07 | 24.58 | 0.52 | 804 | 0.9923 | 0 |
| book, start20 | 7.18 | 22.72 | 0.53 | 809 | 0.9927 | 0 |
| filter, start20 | 6.69 | 22.2 | 0.5 | 801 | 0.9921 | 0 |
| bound, exact_dates | 6.3 | 22.77 | 0.48 | 816 | 0.9919 | 0 |

By calendar year, percent (2017 starts in May):

| Year | Rule | SPY at its exposure | SPY |
|---|---|---|---|
| 2017 | 11.2 | 12.38 | 13.78 |
| 2018 | -8.19 | -1.79 | -4.46 |
| 2019 | 5.34 | 15.75 | 31.13 |
| 2020 | 13.35 | 6.57 | 18.49 |
| 2021 | 26.35 | 24.24 | 28.62 |
| 2022 | -3.76 | -16.61 | -18.17 |
| 2023 | 4.47 | 19.8 | 26.19 |
| 2024 | 6.31 | 21.69 | 24.89 |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| book, 1x | 0.75 | 0.32 | 2.92% | 136 | 732 | 811 | 50% | 1.47 | 48.3 / 40 |
| filter, 1x | 0.68 | 0.29 | 2.95% | 141 | 737 | 808 | 49% | 1.41 | 48.2 / 40 |
| book, 2x | 0.73 | 0.32 | 2.93% | 136 | 732 | 813 | 50% | 1.46 | 48.2 / 40 |
| filter, 2x | 0.71 | 0.31 | 2.96% | 132 | 728 | 808 | 49% | 1.44 | 48.3 / 40 |
| book, 3x | 0.65 | 0.26 | 2.96% | 144 | 740 | 819 | 48% | 1.39 | 48.0 / 40 |
| filter, 3x | 0.72 | 0.32 | 2.94% | 116 | 712 | 807 | 49% | 1.44 | 48.4 / 40 |
| book, 0x | 0.76 | 0.35 | 2.94% | 116 | 712 | 813 | 50% | 1.47 | 48.2 / 40 |
| filter, 0x | 0.77 | 0.35 | 2.93% | 116 | 712 | 812 | 50% | 1.49 | 48.2 / 40 |
| book, start5 | 0.74 | 0.36 | 2.95% | 110 | 706 | 813 | 49% | 1.44 | 48.1 / 40 |
| filter, start5 | 0.75 | 0.34 | 2.95% | 115 | 711 | 813 | 49% | 1.46 | 48.1 / 40 |
| book, start10 | 0.73 | 0.31 | 2.94% | 141 | 737 | 812 | 50% | 1.45 | 48.3 / 40 |
| filter, start10 | 0.75 | 0.33 | 2.95% | 116 | 712 | 805 | 50% | 1.46 | 48.2 / 42 |
| book, start15 | 0.75 | 0.33 | 2.94% | 136 | 732 | 814 | 49% | 1.46 | 48.0 / 40 |
| filter, start15 | 0.71 | 0.29 | 2.97% | 144 | 740 | 804 | 49% | 1.44 | 48.2 / 40 |
| book, start20 | 0.73 | 0.32 | 2.92% | 116 | 712 | 809 | 49% | 1.44 | 48.1 / 40 |
| filter, start20 | 0.68 | 0.30 | 2.95% | 116 | 712 | 801 | 49% | 1.41 | 48.3 / 41 |
| bound, exact_dates | 0.65 | 0.28 | 2.92% | 143 | 739 | 816 | 49% | 1.38 | 48.1 / 40 |
