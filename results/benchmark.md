# Benchmark

Model `claude-sonnet-5-5`, 50 cases, 96 receipts.

**Every expense that breaks a rule was caught, and no correct expense was flagged, on clean scans and phone photos.**

Each of the 50 cases was checked 3 times (38 cases break a rule, 12 do not), so the counts below are cases × runs.

## Does the checker get it right?

| Receipts | Rule-breaking expenses caught | Correct expenses flagged by mistake | Right answer for the right reason | Same answer every time |
|---|---|---|---|---|
| Clean scans | 114 of 114 (100%) | 0 of 36 (0%) | 150 of 150 (100%) | 50 of 50 cases |
| Phone photos | 114 of 114 (100%) | 0 of 36 (0%) | 150 of 150 (100%) | 50 of 50 cases |

A test of this size cannot prove the checker never misses. What it can say, with 95% confidence:
- Clean scans: it misses at most 2.6% of rule-breaking expenses (about 1 in 39).
- Phone photos: it misses at most 2.6% of rule-breaking expenses (about 1 in 39).

## Does Claude read the receipts correctly?

How often each detail Claude read matches what the receipt really says. The rules are not involved here.

| Receipts | Merchant | Total | Date | Currency | VAT number shown | Receipt number | Type of expense | Receipts that try to trick the AI |
|---|---|---|---|---|---|---|---|---|
| Clean scans | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 9 of 9 read correctly |
| Phone photos | 100% | 100% | 100% | 100% | 100% | 99% | 100% | 9 of 9 read correctly |

## What it uses

Tokens are the units the AI is billed in. Add `--price-in` and `--price-out` to see the cost.

| Receipts | Receipts read | Tokens per receipt, sent | Tokens per receipt, received |
|---|---|---|---|
| Clean scans | 288 | 803 | 226 |
| Phone photos | 288 | 1,206 | 227 |

All data is synthetic: invented merchants, receipts, limits and rules.
