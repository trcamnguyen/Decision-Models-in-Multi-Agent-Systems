def set_left_most_unset_bit(n):
    if n == 0:
        return 1
    if (n & (n + 1)) == 0:
        return n
    mask = 1
    while (n & mask) != 0:
        mask <<= 1
    return n | mask