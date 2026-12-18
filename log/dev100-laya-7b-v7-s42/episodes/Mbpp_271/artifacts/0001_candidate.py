def even_Power_Sum(n):
    return sum((2 * i) ** 5 for i in range(1, n + 1))

# Test the function
assert even_Power_Sum(2) == 1056