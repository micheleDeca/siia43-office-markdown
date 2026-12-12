from siia43.converters.documents.postprocess import finish, shift_headings


def test_headings_start_from_one():
    assert finish("## A\n\n### B") == "# A\n\n## B\n"
    assert finish("# A\n\n### B") == "# A\n\n### B\n"


def test_code_is_untouched():
    code = "```\n# commento\n\n\n\n|  a  |  b  |\n```"
    assert finish(code) == code + "\n"
    assert shift_headings(code, 1) == code


def test_tables_are_compact_and_have_a_header():
    assert finish("|   |   |\n|---|:-:|\n| A   | B\\|C |\n| 1 |  |") == "| A | B\\|C |\n| --- | --- |\n| 1 |  |\n"


def test_blank_lines_and_empty_output():
    assert finish("a\n\n\n \n\nb\n\n") == "a\n\nb\n"
    assert finish(" \n\n") == ""
