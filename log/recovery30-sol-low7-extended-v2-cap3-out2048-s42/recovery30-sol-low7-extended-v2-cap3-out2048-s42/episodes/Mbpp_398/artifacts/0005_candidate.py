def sum_of_digits(numbers):
    if not all(isinstance(num, int) for num in numbers):
        raise TypeError("All elements in the list must be integers")
    return sum(sum(int(digit) for digit in str(abs(number))) for number in numbers)

# Test the function
assert sum_of_digits([10, 2, 56]) == 14
assert sum_of_digits([-10, -2, -56]) == 14
assert sum_of_digits([]) == 0