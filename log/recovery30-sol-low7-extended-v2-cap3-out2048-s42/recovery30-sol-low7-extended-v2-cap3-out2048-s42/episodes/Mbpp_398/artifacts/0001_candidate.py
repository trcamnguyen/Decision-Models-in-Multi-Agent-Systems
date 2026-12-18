def sum_of_digits(numbers):
    return sum(sum(int(digit) for digit in str(abs(number))) for number in numbers)

# Test the function
assert sum_of_digits([10, 2, 56]) == 14