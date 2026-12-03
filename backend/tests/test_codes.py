from app.core import codes


def test_codes_are_six_chars_from_the_alphabet():
    for _ in range(200):
        c = codes.new_join_code()
        assert len(c) == 6 and set(c) <= set(codes.ALPHABET)


def test_normalise_forgives_case_spaces_and_lookalikes():
    assert codes.normalise(" ab c-d2e ") == "ABCD2E"
    assert codes.normalise("0O1I") == ""  # none of these are in the alphabet
