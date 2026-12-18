def amicable_numbers_sum(limit):
    def sum_of_divisors(n):
        return sum(i for i in range(1, n) if n % i == 0)

    amicable_sum = 0
    for a in range(2, limit + 1):
        b = sum_of_divisors(a)
        if a != b and sum_of_divisors(b) == a:
            amicable_sum += a + b
    return amicable_sum

assert amicable_numbers_sum(999) == 31626