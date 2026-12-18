def count_binary_seq(n):
    from math import comb
    count = 0
    for i in range(n + 1):
        count += comb(n, i) ** 2
    return count