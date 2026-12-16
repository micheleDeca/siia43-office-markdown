import csv
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from siia43.eval.documents.review_app import (FIELDS, Store, doubt_items, make_handler, page_refs, render, split_pages, table_head,
                                              split_slides)

DOC = "# Titolo del documento\n\nPrimo paragrafo della prima pagina.\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |\n\nSecondo paragrafo che sta nella seconda pagina.\n"


def test_pieces_put_together_give_back_the_document():
    pages = ["Titolo del documento\nPrimo paragrafo della prima pagina.", "", "Secondo paragrafo che sta nella seconda pagina."]
    pieces = split_pages(DOC, pages)
    assert "".join(pieces) == DOC
    assert pieces[1] == "" and pieces[2].startswith("Secondo paragrafo")


def test_an_index_at_the_start_does_not_pull_the_pages_back():
    md = ("# Regolamento\n\nIndice\n\nArticolo uno disposizioni generali\n\nArticolo due termini di presentazione\n\n"
          "## Articolo uno disposizioni generali\n\nIl presente regolamento disciplina la definizione agevolata.\n\n"
          "## Articolo due termini di presentazione\n\nLa domanda si presenta entro il termine previsto.\n")
    pages = ["Regolamento Indice Articolo uno disposizioni generali Articolo due termini di presentazione",
             "Articolo uno disposizioni generali Il presente regolamento disciplina la definizione agevolata.",
             "Articolo due termini di presentazione La domanda si presenta entro il termine previsto."]
    pieces = split_pages(md, pages)
    assert [p.splitlines()[0] for p in pieces] == ["# Regolamento", "## Articolo uno disposizioni generali",
                                                    "## Articolo due termini di presentazione"]


def test_a_paragraph_across_two_pages_stays_where_it_starts():
    md = "Un paragrafo lungo che comincia qui e finisce dopo il salto di pagina.\n\nPoi un paragrafo nuovo.\n"
    pieces = split_pages(md, ["Un paragrafo lungo che comincia qui", "e finisce dopo il salto di pagina. Poi un paragrafo nuovo."])
    assert pieces == ["Un paragrafo lungo che comincia qui e finisce dopo il salto di pagina.\n\n", "Poi un paragrafo nuovo.\n"]


def test_a_table_across_pages_is_cut_between_rows_and_shown_with_its_header():
    md = "| Nome | Ruolo |\n| --- | --- |\n| Anna Rossi | prima pagina |\n| Bruno Bianchi | seconda pagina |\n"
    pieces = split_pages(md, ["Nome Ruolo Anna Rossi prima pagina", "Bruno Bianchi seconda pagina"])
    assert pieces[1] == "| Bruno Bianchi | seconda pagina |\n"
    head = table_head(pieces[0], pieces[1])
    assert head == "| Nome | Ruolo |\n| --- | --- |\n" and "<table>" in render(head + pieces[1])


def test_slides_are_split_on_their_markers():
    md = "<!-- slide 1 -->\n\n# Uno\n\n<!-- slide 2 -->\n\n# Due\n"
    assert split_slides(md) == {1: "<!-- slide 1 -->\n\n# Uno\n\n", 2: "<!-- slide 2 -->\n\n# Due\n"}


def test_render_keeps_line_breaks_in_cells_and_nothing_else_from_html():
    out = render("| a |\n| --- |\n| x<br>y |\n\n<script>alert(1)</script>\n\n<!-- image -->\n")
    assert "x<br>y" in out and "<script>" not in out and 'class="pic"' in out


def test_simple_doubts_go_to_the_page_they_cite(tmp_path):
    (tmp_path / "dubbi-agente.md").write_text("**reale001** (documento, 3 pagine)\n1. p. 2: primo dubbio.\n2. secondo dubbio.\n")
    (tmp_path / "dubbi-semplici.json").write_text(json.dumps({"reale001": [
        {"testo": "«Bilancio» è un titolo.", "da": [1], "cerca": ["Bilancio 2025"]},
        {"testo": "Regola generale.", "da": [0], "pagine": [3]},
        {"testo": "Niente da cercare.", "da": [], "originale": "nota del lotto"}]}))
    chunks = ["# Premessa\n\n", "## Bilancio 2025\n\ntesto\n\n", "fine\n"]
    items = doubt_items(tmp_path, "reale001", chunks, [1, 2, 3])
    assert [d["pagine"] for d in items] == [[2], [3], [1]]
    assert [d["originale"] for d in items] == ["secondo dubbio.", "p. 2: primo dubbio.", "nota del lotto"]
    assert doubt_items(tmp_path, "reale002", chunks, [1, 2, 3]) == []


def test_without_simple_doubts_the_agent_text_is_used(tmp_path):
    (tmp_path / "dubbi-agente.md").write_text("**reale001** (documento, 3 pagine)\n1. pp. 2–3: una tabella.\n")
    items = doubt_items(tmp_path, "reale001", ["a", "b", "c"], [1, 2, 3])
    assert items == [{"testo": "pp. 2–3: una tabella.", "originale": "", "cerca": [], "pagine": [2, 3]}]


def test_page_references_in_the_doubts():
    assert page_refs("pp. 2–4: tabella; p. 8 e p. 10", 9) == [2, 3, 4, 8]
    assert page_refs("Diapositive 5, 7, 10, 11: etichette", 21) == [5, 7, 10, 11]


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "agente").mkdir()
    (tmp_path / "pagine" / "reale001").mkdir(parents=True)
    (tmp_path / "pagine" / "reale001" / "pagina-01.png").write_bytes(b"\x89PNG")
    (tmp_path / "pagine" / "reale001" / "pagina-01.txt").write_text("Titolo")
    for where in (tmp_path, tmp_path / "agente"):
        (where / "reale001.md").write_text("# Titolo\n\nTesto.\n")
    with open(tmp_path / "revisione.tsv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t")
        writer.writeheader()
        writer.writerow({"nome": "reale001", "famiglia": "documento", "fascia": "piccolo", "stato": "da controllare",
                         "cosa è cambiato": ""})
    (tmp_path / "dubbi-agente.md").write_text("## Lotto 1\n\n**reale001** (documento, 1 pagina)\n1. p. 1: titolo dubbio.\n")
    return tmp_path


def test_saving_writes_the_files_and_the_agreement(folder):
    store = Store(folder)
    assert store.file("reale001")["dubbi"] == [{"testo": "p. 1: titolo dubbio.", "originale": "", "cerca": [],
                                               "pagine": [1], "giudizio": ""}]
    store.save("reale001", "Titolo\n\nTesto.\n", True, "titolo\tnon era un titolo", {"0": "sbagliato"})
    row = store.rows()[0]
    assert row["stato"] == "fatto" and "Titoli" in row["cosa è cambiato"] and row["cosa è cambiato"].endswith("titolo non era un titolo")
    assert (folder / "reale001.md").read_text() == "Titolo\n\nTesto.\n"
    assert (folder / "agente" / "reale001.md").read_text() == "# Titolo\n\nTesto.\n"
    assert json.loads((folder / "revisione.json").read_text())["dubbi"] == {"reale001": {"0": "sbagliato"}}
    assert store.state()["files"][0]["accordo"]["headings"] == 0


def test_the_server_wants_the_access_code(folder):
    import http.client
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(Store(folder), "segreto", b"<html></html>"))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def get(path, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1])
        conn.request("GET", path, headers={"Cookie": cookie} if cookie else {})
        r = conn.getresponse()
        return r.status, r.getheader("Set-Cookie"), r.read()
    try:
        assert get("/api/stato")[0] == 403
        assert get("/api/stato", "siia43=sbagliato")[0] == 403
        status, cookie, _ = get("/?t=segreto")
        assert status == 302 and cookie.startswith("siia43=segreto")
        assert get("/img/reale001/pagina-01.png", "siia43=segreto")[::2] == (200, b"\x89PNG")
        assert get("/img/reale001/..%2F..%2Frevisione.tsv", "siia43=segreto")[0] == 404
        assert get("/api/file/reale001", "siia43=segreto")[0] == 200
    finally:
        server.shutdown()
