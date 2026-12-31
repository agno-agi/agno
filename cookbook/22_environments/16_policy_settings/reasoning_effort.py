"""Inspect which fingerprint changes when a policy uses more reasoning."""

if __name__ == "__main__":
    if __package__:
        from ._comparison import compare_effort
    else:
        from _comparison import compare_effort

    low, high = compare_effort()
    print("Low effort environment:", low.env_fingerprint)
    print("High effort environment:", high.env_fingerprint)
    print("Low effort policy:", low.policy_fingerprint)
    print("High effort policy:", high.policy_fingerprint)
    comparison = high.diff(low)
    print("Policy changed:", comparison.policy_changed)
    print(comparison)
