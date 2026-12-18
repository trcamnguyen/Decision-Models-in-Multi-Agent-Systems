import math

def angle_complex(real, imag):
    if real == 0 and imag == 0:
        return 0
    else:
        return math.atan2(imag, real)