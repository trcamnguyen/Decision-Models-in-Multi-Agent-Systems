def Diff(list1, list2):
    if not list1 and not list2:
        return []
    return list(set(list1) - set(list2))