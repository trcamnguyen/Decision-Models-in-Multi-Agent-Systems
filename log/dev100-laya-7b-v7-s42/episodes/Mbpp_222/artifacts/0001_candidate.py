def check_type(tup):
    if not tup:
        return True
    first_type = type(tup[0])
    return all(isinstance(element, first_type) for element in tup)