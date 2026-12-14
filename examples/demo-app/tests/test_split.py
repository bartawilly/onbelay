import unittest

from split import SplitError, balances, split_even


class SplitEvenTest(unittest.TestCase):
    def test_even_amount_splits_exactly(self):
        self.assertEqual(split_even(900, [1, 2, 3]), {1: 300, 2: 300, 3: 300})

    def test_remainder_goes_to_lowest_ids_first(self):
        self.assertEqual(split_even(1000, [3, 1, 2]), {1: 334, 2: 333, 3: 333})

    def test_shares_always_sum_to_total(self):
        for total in (1, 2, 99, 100, 101, 12345):
            for n in range(1, 8):
                shares = split_even(total, list(range(1, n + 1)))
                self.assertEqual(sum(shares.values()), total, (total, n))

    def test_shares_differ_by_at_most_one_cent(self):
        shares = split_even(1001, [1, 2, 3, 4, 5, 6, 7])
        self.assertLessEqual(max(shares.values()) - min(shares.values()), 1)

    def test_rejects_floats(self):
        with self.assertRaises(SplitError):
            split_even(10.5, [1, 2])

    def test_rejects_bool(self):
        with self.assertRaises(SplitError):
            split_even(True, [1])

    def test_rejects_zero_and_negative(self):
        for bad in (0, -5):
            with self.assertRaises(SplitError):
                split_even(bad, [1])

    def test_rejects_no_members_and_duplicates(self):
        with self.assertRaises(SplitError):
            split_even(100, [])
        with self.assertRaises(SplitError):
            split_even(100, [1, 1])


class BalancesTest(unittest.TestCase):
    def test_payer_is_owed_the_others_shares(self):
        bills = [{"payer_id": 1, "shares": {1: 300, 2: 300, 3: 300}}]
        self.assertEqual(balances(bills, [1, 2, 3]), {1: 600, 2: -300, 3: -300})

    def test_balances_sum_to_zero(self):
        bills = [
            {"payer_id": 1, "shares": split_even(1000, [1, 2, 3])},
            {"payer_id": 2, "shares": split_even(777, [1, 2])},
        ]
        self.assertEqual(sum(balances(bills, [1, 2, 3]).values()), 0)

    def test_member_without_bills_is_zero(self):
        self.assertEqual(balances([], [4]), {4: 0})


if __name__ == "__main__":
    unittest.main()
