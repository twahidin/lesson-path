"""Students' answers to a handout's blanks. For now only `normalise`, the rule two answers are
compared by (a re-upload merges answer lists with it); saving and releasing come later."""

import unicodedata

# An iPad's smart punctuation types curly quotes and primes where the answer has straight ones.
_QUOTES = str.maketrans(
    {**dict.fromkeys("‘’‚‛′", "'"), **dict.fromkeys("“”„‟″", '"')}
)


def normalise(value: str, match_case: bool) -> str:
    """`value` as it is compared: Unicode NFC; curly quotes and primes made straight; every
    Unicode space a space; stripped, with runs of whitespace collapsed to one space; and
    case-folded unless `match_case`."""
    text = unicodedata.normalize("NFC", value).translate(_QUOTES)
    text = " ".join(text.split())  # str.split() splits on every Unicode space
    return text if match_case else text.casefold()
