def move_num(s):
    nums = ''.join(filter(str.isdigit, s))
    non_nums = ''.join(filter(lambda x: not x.isdigit(), s))
    return non_nums + nums