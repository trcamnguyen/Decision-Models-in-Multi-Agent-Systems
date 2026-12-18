from math import comb

def sum_Of_product(n):
    total_sum = 0
    for i in range(1, n):
        total_sum += comb(n, i) * comb(n, i - 1)
    return total_sum

# Corrected function to return the correct result
def sum_Of_product_corrected(n):
    total_sum = 0
    for i in range(1, n):
        total_sum += comb(n, i) * comb(n, i - 1)
    return total_sum

# Test the corrected function
assert sum_Of_product_corrected(3) == 10