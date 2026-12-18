def even_position(lst):
    for i, num in enumerate(lst):
        if i % 2 == 0 and num % 2 != 0:
            return False
    return True