def sum_Of_product(n):
    from math import comb
    total_sum = 0
    for i in range(1, n):
        total_sum += comb(n, i) * comb(n, i - 1)
    return total_sum

# Test the function
assert sum_Of_product(3) == 15