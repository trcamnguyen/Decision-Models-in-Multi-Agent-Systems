def extract_values(input_string):
    import re
    return re.findall(r'"([^"]+)"', input_string)