def set_left_most_unset_bit(n):
    if n == 0:
        return 1
    while n & (n + 1):
        n |= n + 1
    return n | (n + 1)