def differ_At_One_Bit_Pos(a, b):
    return (a ^ b) & ((a ^ b) - 1) == 0