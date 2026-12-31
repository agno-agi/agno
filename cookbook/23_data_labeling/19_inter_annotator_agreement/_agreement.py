"""Calculate agreement for a table of votes. Use None for missing votes.

Chance-corrected scores are undefined (nan) if the expected disagreement
is zero. Raw agreement remains meaningful in that case.
"""

from itertools import combinations
from math import nan
from typing import Optional, Sequence

Matrix = Sequence[Sequence[Optional[str]]]


def raw_agreement(matrix: Matrix) -> float:
    # Observed (raw) agreement: for each item, the fraction of juror pairs
    # that cast the same vote, averaged over items:
    #   P_o = (1/N) * sum_i [ agreeing_pairs_i / total_pairs_i ]
    # Items with fewer than two votes are skipped.
    per_item = []
    for row in matrix:
        values = [v for v in row if v is not None]
        if len(values) < 2:
            continue
        pairs = list(combinations(values, 2))
        agree = sum(1 for x, y in pairs if x == y)
        per_item.append(agree / len(pairs))
    if not per_item:
        raise ValueError("raw_agreement needs at least one item with two votes")
    return sum(per_item) / len(per_item)


def fleiss_kappa(matrix: Matrix) -> float:
    # Fleiss' kappa (equal raters per item, no missing cells):
    #   n_ik  = number of jurors casting vote k on item i
    #   n     = jurors per item, N = items
    #   P_i   = (sum_k n_ik^2 - n) / (n * (n - 1))   per-item agreement
    #   P_bar = (1/N) * sum_i P_i                    observed agreement
    #   p_k   = sum_i n_ik / (N * n)                 vote proportions
    #   P_e   = sum_k p_k^2                          chance agreement
    #   kappa = (P_bar - P_e) / (1 - P_e)
    # Fleiss' kappa has no native missing-data handling: callers must pass
    # the complete rows only.
    if (
        not matrix
        or len(matrix[0]) < 2
        or any(len(row) != len(matrix[0]) for row in matrix)
    ):
        raise ValueError(
            "fleiss_kappa needs the same number of votes per item, at least two"
        )
    if any(v is None for row in matrix for v in row):
        raise ValueError("fleiss_kappa requires complete rows (no missing cells)")
    n = len(matrix[0])
    categories = sorted({v for row in matrix for v in row if v is not None})
    p_bar = 0.0
    totals = {c: 0 for c in categories}
    for row in matrix:
        counts = {c: row.count(c) for c in categories}
        for c in categories:
            totals[c] += counts[c]
        p_bar += (sum(counts[c] ** 2 for c in categories) - n) / (n * (n - 1))
    p_bar /= len(matrix)
    total = len(matrix) * n
    p_e = sum((totals[c] / total) ** 2 for c in categories)
    if p_e == 1.0:
        return nan
    return (p_bar - p_e) / (1 - p_e)


def krippendorff_alpha(matrix: Matrix) -> float:
    # Krippendorff's alpha for nominal data; missing cells allowed.
    # 1. Keep only units (items) with >= 2 pairable (non-missing) values -
    #    the recused cell simply contributes no pairs.
    # 2. Coincidence matrix: within each unit with m_u values, every ordered
    #    pair of values (c, k) from different jurors adds 1/(m_u - 1) to o_ck.
    # 3. Marginals: n_c = sum_k o_ck, n = sum_c n_c.
    # 4. Nominal disagreement (delta = 1 when c != k, else 0):
    #      D_o = sum_{c != k} o_ck
    #      D_e = sum_{c != k} n_c * n_k / (n - 1)
    #    alpha = 1 - D_o / D_e
    categories = sorted({v for row in matrix for v in row if v is not None})
    o = {c: {k: 0.0 for k in categories} for c in categories}
    for row in matrix:
        values = [v for v in row if v is not None]
        m = len(values)
        if m < 2:
            continue
        for i, c in enumerate(values):
            for j, k in enumerate(values):
                if i != j:
                    o[c][k] += 1 / (m - 1)
    n_c = {c: sum(o[c].values()) for c in categories}
    n = sum(n_c.values())
    if n < 2:
        raise ValueError("krippendorff_alpha needs at least one item with two votes")
    d_o = sum(o[c][k] for c in categories for k in categories if c != k)
    d_e = sum(
        n_c[c] * n_c[k] / (n - 1) for c in categories for k in categories if c != k
    )
    if d_e == 0.0:
        return nan
    return 1 - d_o / d_e


def cohen_kappa(a: Sequence[Optional[str]], b: Sequence[Optional[str]]) -> float:
    # Cohen's kappa for two jurors, over the items both voted on:
    #   p_o   = fraction of items with identical votes
    #   p_e   = sum_k p_a(k) * p_b(k)   (product of per-juror marginals)
    #   kappa = (p_o - p_e) / (1 - p_e)
    if len(a) != len(b):
        raise ValueError("Pass one column per rater and use None for missing votes")
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    n = len(pairs)
    if n == 0:
        raise ValueError("cohen_kappa needs at least one co-voted item")
    p_o = sum(1 for x, y in pairs if x == y) / n
    categories = sorted({v for pair in pairs for v in pair})
    p_e = sum(
        (sum(1 for x, _ in pairs if x == c) / n)
        * (sum(1 for _, y in pairs if y == c) / n)
        for c in categories
    )
    if p_e == 1.0:
        return nan
    return (p_o - p_e) / (1 - p_e)


def print_agreement(matrix: Matrix, names: tuple[str, ...]) -> None:
    complete = [row for row in matrix if None not in row]
    print(f"Raw agreement: {raw_agreement(matrix):.3f}")
    print(f"Krippendorff's alpha: {krippendorff_alpha(matrix):.3f}")
    print(
        f"Fleiss' kappa ({len(complete)}/{len(matrix)} complete rows): {fleiss_kappa(complete):.3f}"
    )
    for i, j in combinations(range(len(names)), 2):
        score = cohen_kappa([row[i] for row in matrix], [row[j] for row in matrix])
        print(f"Cohen's kappa ({names[i]} vs {names[j]}): {score:.3f}")
