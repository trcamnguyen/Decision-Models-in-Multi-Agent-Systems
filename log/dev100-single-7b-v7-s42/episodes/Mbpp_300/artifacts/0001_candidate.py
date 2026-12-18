import math

def count_binary_seq(n):
    if n == 0:
        return 1.0
    count = 0
    for i in range(2**n):
        binary_str = format(i, f'0{2*n}b')
        if sum(int(bit) for bit in binary_str[:n]) == sum(int(bit) for bit in binary_str[n:]):
            count += 1
    return count / 2**n

# Test the function
assert math.isclose(count_binary_seq(1), 2.0, rel_tol=0.001)