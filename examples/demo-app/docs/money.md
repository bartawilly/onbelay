# Money rules

Code: `split.py`. Any change to it updates this page in the same change.

## Representation

- Every amount is an **integer number of cents**: `total_cents` on a bill, `cents` on a share, and every balance.
- A float, a string or a boolean is refused with a 400 before anything is written. The database also refuses a non-integer amount (`CHECK typeof(...) = 'integer'`).
- The page converts typed text such as `12.50` to cents by parsing the digits, never with floating point.

## Splitting a bill

- `split_even(total_cents, member_ids)` gives each member `total_cents // n`, then one extra cent to each of the lowest `total_cents % n` member ids.
- So shares differ by at most one cent, always sum to the bill's total, and do not depend on the order members are listed in.
- Example: 1000 cents across members 1, 2, 3 is 334, 333, 333.

## Balances

- A member's balance is what they paid minus the shares they owe.
- The balances of a group always sum to zero. `tests/test_split.py` checks it.

## Invariants

1. Shares of a bill sum to its total.
2. Balances of a group sum to zero.
3. No amount is ever a fraction of a cent.
