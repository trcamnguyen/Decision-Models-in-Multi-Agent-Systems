import re

def find_adverb_position(sentence):
    adverb_pattern = r"\b\w+ly\b"
    match = re.search(adverb_pattern, sentence)
    if match:
        start = match.start()
        end = match.end()
        adverb = match.group()
        return (start, end, adverb)
    else:
        return None