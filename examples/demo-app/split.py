"""Money rules for the demo. Every amount is an integer number of cents (see docs/money.md)."""


class SplitError(ValueError):
    pass


def _cents(value, what):
    # bool is a subclass of int; a float can carry a fraction of a cent.
    if isinstance(value, bool) or not isinstance(value, int):
        raise SplitError("%s must be an integer number of cents" % what)
    return value


def split_even(total_cents, member_ids):
    """Split total_cents across member_ids. Shares differ by at most one cent and sum to the total.

    The leftover cents go to the lowest member ids, so the result never depends on input order.
    """
    total = _cents(total_cents, "total_cents")
    if total <= 0:
        raise SplitError("total_cents must be positive")
    ids = sorted(member_ids)
    if not ids:
        raise SplitError("a bill needs at least one member")
    if len(set(ids)) != len(ids):
        raise SplitError("member ids must be unique")
    base, extra = divmod(total, len(ids))
    return {mid: base + (1 if i < extra else 0) for i, mid in enumerate(ids)}


def balances(bills, member_ids):
    """Net position per member in cents: what they paid minus what they owe. Sums to zero."""
    out = {mid: 0 for mid in member_ids}
    for bill in bills:
        shares = bill["shares"]
        out[bill["payer_id"]] = out.get(bill["payer_id"], 0) + sum(shares.values())
        for mid, cents in shares.items():
            out[mid] = out.get(mid, 0) - _cents(cents, "share")
    return out
