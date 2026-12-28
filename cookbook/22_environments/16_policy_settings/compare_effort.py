"""Compare pass rates for low and high reasoning effort."""

if __name__ == "__main__":
    if __package__:
        from ._comparison import compare_effort
    else:
        from _comparison import compare_effort

    low, high = compare_effort()
    print("Low effort")
    print(low)
    print("High effort")
    print(high)
    print(high.diff(low))
