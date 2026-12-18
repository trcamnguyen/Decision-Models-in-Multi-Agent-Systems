def is_polite(n):
    count = 0
    num = 0
    while count < n:
        num += 1
        if num & (num - 1) != 0:
            count += 1
    return num