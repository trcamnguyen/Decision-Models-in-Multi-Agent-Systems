def cummulative_sum(tuple_list):
    return sum(sum(sub_tuple) for sub_tuple in tuple_list)