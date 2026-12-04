import pytest

from app.services import roster
from app.services.roster import RosterError, RosterLine


def test_parse_excel_csv():
    text = "﻿Name,Student ID\r\n\"Tan, Aisha\",S123,\r\n\r\nBen Lim,,\r\n"
    assert roster.parse(text) == [RosterLine("Tan, Aisha", "S123"), RosterLine("Ben Lim", "")]


def test_parse_pasted_names_one_per_line():
    assert [l.name for l in roster.parse("Aisha Tan\n  Ben   Lim \n")] == ["Aisha Tan", "Ben Lim"]


def test_parse_reports_duplicates_and_long_names_by_line():
    with pytest.raises(RosterError) as e:
        roster.parse("Aisha\naisha\n" + "x" * 41)
    assert e.value.problems == [
        "Line 2: Aisha is already on line 1",
        "Line 3: a name is at most 40 characters",
    ]


@pytest.mark.parametrize("first", ["Name", "name", "NAME,Student ID", " Name , ref"])
def test_header_row_is_skipped_only_when_first_cell_is_name(first):
    assert [l.name for l in roster.parse(f"{first}\nAisha\n")] == ["Aisha"]


def test_a_student_called_name_further_down_is_kept():
    assert [l.name for l in roster.parse("Name\nAisha\nName\n")] == ["Aisha", "Name"]


def test_a_student_called_name_on_the_first_line_with_more_text_is_kept():
    assert [l.name for l in roster.parse("Name Tan\nAisha\n")] == ["Name Tan", "Aisha"]


def test_a_row_with_a_ref_but_no_name_is_a_problem():
    with pytest.raises(RosterError) as e:
        roster.parse("Aisha\n,S9\n")
    assert e.value.problems == ["Line 2: a name is required"]


def test_nothing_to_add_is_a_problem():
    with pytest.raises(RosterError) as e:
        roster.parse("Name\n\n  \n")
    assert e.value.problems == ["No names found"]


def test_tab_separated_excel_paste_with_header():
    text = "Name\tStudent ID\nAisha Tan\tS123\nBen Lim\t\n"
    assert roster.parse(text) == [RosterLine("Aisha Tan", "S123"), RosterLine("Ben Lim", "")]


def test_one_column_paste_without_tabs_still_works():
    assert roster.parse("Aisha Tan\nBen Lim\n") == [RosterLine("Aisha Tan"), RosterLine("Ben Lim")]


def test_lines_carry_their_source_line_number():
    assert [l.line for l in roster.parse("Name\n\nAisha\nBen\n")] == [3, 4]
