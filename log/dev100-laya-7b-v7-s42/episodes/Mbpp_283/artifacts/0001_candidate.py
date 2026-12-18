def validate(n):
    digit_count = [0] * 10
    while n > 0:
        digit = n % 10
        digit_count[digit] += 1
        if digit_count[digit] > digit:
            return False
        n //= 10
    return True