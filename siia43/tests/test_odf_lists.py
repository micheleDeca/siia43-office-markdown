import pytest
from lxml import etree

from siia43.converters.documents.odf_lists import join_lists

NS = 'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'


def item(text, level=1):
    """Una voce come la scrive LibreOffice: un elenco a sé, con i livelli superiori vuoti."""
    xml = f"<text:p>{text}</text:p>"
    for _ in range(level):
        xml = f"<text:list><text:list-item>{xml}</text:list-item></text:list>"
    return xml


def outline(xml, slides):
    root = etree.fromstring(f"<r {NS}>{xml}</r>")
    join_lists(root, slides)
    return [(len([a for a in p.iterancestors() if a.tag.endswith("}list")]), p.text) for p in root.iter("{*}p")], \
        sum(e.tag.endswith("}list") for e in root)


def test_levels_and_order_are_kept():
    levels = [(1, "a"), (2, "b"), (3, "c"), (3, "d"), (2, "e"), (1, "f"), (3, "g")]
    assert outline("".join(item(t, n) for n, t in levels), slides=True) == (levels, 1)


@pytest.mark.parametrize("second, lists", [
    (item("b"), 2),                                                         # due elenchi veri restano due
    (item("b", 2), 1),                                                      # comincia dal secondo livello: continua
    (item("b").replace("<text:list>", '<text:list text:continue-numbering="true">'), 1),
    ("<text:p>in mezzo</text:p>" + item("b", 2), 2)])
def test_in_a_document_separate_lists_stay_separate(second, lists):
    assert outline(item("a") + second, slides=False)[1] == lists
