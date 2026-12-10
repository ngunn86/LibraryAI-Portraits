"""F-02 builder's unit tests: edge cases of the authors list reader."""

from portraits.teachers.authors import parse_authors

HEADER = "name,aliases,dates,stream,tier,status,key_works"


def test_f02_byte_order_mark_is_ignored():
    text = "\ufeff" + HEADER + "\nA Teacher,,1850-1920,Unity,1,active,\n"
    read = parse_authors(text.encode("utf-8"))
    assert [r.name for r in read.rows] == ["A Teacher"]


def test_f02_blank_lines_are_skipped_and_numbering_follows_records():
    text = HEADER + "\n\nA Teacher,,1850-1920,Unity,1,active,\n"
    read = parse_authors(text)
    assert [(r.row, r.name) for r in read.rows] == [(3, "A Teacher")]


def test_f02_future_year_follows_the_given_current_year():
    text = HEADER + "\nA Teacher,,1950-2030,Unity,1,active,\n"
    assert parse_authors(text, current_year=2040).problems == []
    assert [p.reason for p in parse_authors(text, current_year=2026).problems] == ["future_year"]


def test_f02_header_names_ignore_case_and_spaces_and_status_ignores_case():
    text = " Name ,Aliases,DATES,stream,tier, Status ,key_works\nA Teacher,,,Unity,1, Active ,\n"
    assert [r.name for r in parse_authors(text).rows] == ["A Teacher"]


def test_f02_square_bracket_notes_are_removed_from_key_works():
    text = HEADER + "\nA Teacher,,,Unity,1,active,First Book [2nd ed.; 1910]; Second Book\n"
    assert parse_authors(text).rows[0].key_works == ["First Book", "Second Book"]
