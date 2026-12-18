import math

def angle_complex(real, imag):
    if real == 0:
        if imag > 0:
            return math.pi / 2
        elif imag < 0:
            return -math.pi / 2
        else:
            return 0
    else:
        return math.atan2(imag, real)