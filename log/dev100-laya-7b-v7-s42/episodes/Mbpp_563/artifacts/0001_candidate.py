import re

def extract_values(input_string):
    pattern = r'"([^"]+)"'
    matches = re.findall(pattern, input_string)
    return matches