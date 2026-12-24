New receipts, 100, one run per prompt.

|  | v2_strict, old retry | v3_line_price, no retry | v3_line_price, fresh retry |
| --- | --- | --- | --- |
| Fully right receipts | 33.0% (33/100; 25%–43%) | 42.0% (42/100; 33%–52%) | 42.0% (42/100; 33%–52%) |
| Total accuracy | 100.0% (99/99; 96%–100%) | 99.0% (98/99; 94%–100%) | 99.0% (98/99; 94%–100%) |
| Line-item precision | 79.1% (287/363; 75%–83%) | 85.3% (302/354; 81%–89%) | 85.3% (302/354; 81%–89%) |
| Line-item recall | 91.4% (287/314; 88%–94%) | 96.2% (302/314; 93%–98%) | 96.2% (302/314; 93%–98%) |
| Hallucination rate | 12.2% (40/329; 9%–16%) | 10.9% (36/329; 8%–15%) | 10.9% (36/329; 8%–15%) |
| Receipts failing a check | 30 | 19 | 18 |
| Wrong totals | 0 | 1 | 1 |
| Wrong totals that pass the checks | 0 | 0 | 0 |
| Seconds per receipt | 22.4 | 15.5 | 19.5 |

Main comparison, v2_strict, old retry against v3_line_price, no retry. Receipts only the new setup read fully right: 9. Only the old one: 0. Sign test p = 0.004.

| Claims | v2_strict, old retry | v3_line_price, no retry | v3_line_price, fresh retry |
| --- | --- | --- | --- |
| Claims with a problem that were flagged | 40 of 40 | 40 of 40 | 40 of 40 |
| Approved automatically | 44.9% (48/107; 36%–54%) | 52.3% (56/107; 43%–62%) | 52.3% (56/107; 43%–62%) |
| Honest claims flagged | 19 | 11 | 11 |
| Of those, only because of reading errors | 14 | 6 | 6 |
| Wrong approvals | 0 | 0 | 0 |
