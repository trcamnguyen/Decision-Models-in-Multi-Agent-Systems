def remove_kth_element(lst, k):
    if k < 0 or k >= len(lst):
        return lst
    return lst[:k] + lst[k+1:]