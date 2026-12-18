def validate(n):
    digit_count = {}
    for digit in str(n):
        if digit in digit_count:
            digit_count[digit] += 1
        else:
            digit_count[digit] = 1
    for digit, count in digit_count.items():
        if count > int(digit):
            return False
    return True