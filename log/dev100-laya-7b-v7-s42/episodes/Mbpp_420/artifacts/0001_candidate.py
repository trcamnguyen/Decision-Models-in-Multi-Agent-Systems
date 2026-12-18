def cube_Sum(n):
    return sum((2 * i) ** 3 for i in range(1, n + 1))

# Test the function
assert cube_Sum(2) == 72