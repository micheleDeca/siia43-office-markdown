"""La pagina web di prova: accesso, caricamento, conversione vera da capo a fondo, dettaglio, celle, arresto."""
import http.client
import json
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import openpyxl
import pytest

from siia43.web import Errore, Prove, make_handler, relative, render

CODE = "codice-di-prova"


@pytest.fixture
def server(tmp_path):
    prove = Prove(tmp_path / "web")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), None)
    port = httpd.server_address[1]
    httpd.RequestHandlerClass = make_handler(prove, CODE, b"<html>pagina</html>", {f"127.0.0.1:{port}"})
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield prove, port
    httpd.shutdown()
    for pid, process in prove._processes.items():
        if process.poll() is None:
            process.kill()
            process.wait()


def call(port, method, path, body=None, cookie=True, header=True, raw=False):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = {}
    if cookie:
        headers["Cookie"] = f"siia43={CODE}"
    if header:
        headers["X-Siia43"] = "1"
    data = body if raw else (json.dumps(body).encode() if body is not None else None)
    conn.request(method, path, body=data, headers=headers)
    response = conn.getresponse()
    payload = response.read()
    conn.close()
    try:
        return response.status, json.loads(payload)
    except ValueError:                                  # non è JSON: la pagina, un Markdown, un'immagine
        return response.status, payload


def _workbook(path: Path, rows) -> bytes:
    wb = openpyxl.Workbook()
    for row in rows:
        wb.active.append(row)
    wb.save(path)
    return path.read_bytes()


def _wait(port, pid, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _, status = call(port, "GET", f"/api/prove/{pid}")
        if not status["in_corso"] and status["esecuzioni"] and status["righe"] and status["righe"][-1].startswith("[uscita"):
            return status
        time.sleep(0.2)
    raise TimeoutError


def test_paths_of_uploaded_files_stay_inside():
    assert str(relative("a/b/c.xlsx")) == "a/b/c.xlsx"
    assert str(relative("./a//b.docx")) == "a/b.docx"
    for bad in ["../fuori.docx", "a/../../b", "/etc/passwd", "", "_siia43/registry.sqlite"]:
        with pytest.raises(Errore):
            relative(bad)


def test_access_needs_the_code_and_the_header(server):
    _, port = server
    assert call(port, "GET", "/api/prove", cookie=False)[0] == 403
    assert call(port, "GET", "/", cookie=False)[0] == 403
    assert call(port, "POST", "/api/prove", {"nome": "x"}, header=False)[0] == 403
    status, page = call(port, "GET", "/")
    assert status == 200 and b"pagina" in page
    conn = http.client.HTTPConnection("127.0.0.1", port)
    conn.request("GET", f"/?codice={CODE}")
    response = conn.getresponse()
    assert response.status == 303 and f"siia43={CODE}" in response.getheader("Set-Cookie")
    conn.close()
    conn = http.client.HTTPConnection("127.0.0.1", port)          # un altro nome di host: niente
    conn.request("GET", "/api/prove", headers={"Host": "attacco.example:80", "Cookie": f"siia43={CODE}"})
    assert conn.getresponse().status == 403
    conn.close()


def test_upload_run_and_look_at_the_results(server, tmp_path):
    prove, port = server
    status, info = call(port, "POST", "/api/prove", {"nome": "fogli"})
    assert status == 201 and info["caricati"]
    pid = info["id"]
    data = _workbook(tmp_path / "a.xlsx", [["Ufficio", "Totale"], ["Bari", 3], ["<script>x</script>", 4]])
    assert call(port, "PUT", f"/api/prove/{pid}/carica?percorso=sotto/a.xlsx", data, raw=True)[0] == 201
    assert call(port, "PUT", f"/api/prove/{pid}/carica?percorso=leggimi.txt", b"testo", raw=True)[0] == 201
    assert call(port, "PUT", f"/api/prove/{pid}/carica?percorso=../b.xlsx", data, raw=True)[0] == 400
    assert not (Path(info["ingresso"]).parent / "b.xlsx").exists()

    assert call(port, "POST", f"/api/prove/{pid}/avvia", {"worker": 1})[0] == 200
    status = _wait(port, pid)
    assert status["conteggi"]["done"] == 1 and status["conteggi"]["skipped"] == 1
    assert any("siia43.cli run" in line for line in status["righe"]) and status["righe"][-1] == "[uscita 0]"
    assert status["tipi"]["xlsx"] == {"done": 1}

    _, files = call(port, "GET", f"/api/prove/{pid}/file?stato=done")
    assert [f["path"] for f in files["file"]] == ["sotto/a.xlsx"]
    fid = files["file"][0]["id"]
    _, detail = call(port, "GET", f"/api/prove/{pid}/file/{fid}")
    assert detail["tool"] == "sheets" and detail["foglio"]
    assert "<td>Bari</td>" in detail["html"]
    assert "&lt;script&gt;" in detail["html"] and "<script>" not in detail["html"]     # niente HTML dai file
    assert [a["event"] for a in detail["tentativi"]] == ["attempt", "outcome"]
    _, cells = call(port, "GET", f"/api/prove/{pid}/file/{fid}/celle")
    assert cells[0]["righe"][1] == ["Bari", "3"] and cells[0]["altezza"] == 3
    status, md = call(port, "GET", f"/api/prove/{pid}/file/{fid}/md")
    assert status == 200 and b"| Bari | 3 |" in md
    assert call(port, "GET", f"/api/prove/{pid}/resoconto")[1]["markdown"].startswith("# Resoconto")
    assert call(port, "POST", f"/api/prove/{pid}/resoconto")[0] == 200
    _, files = call(port, "GET", f"/api/prove/{pid}/file?cerca=leggimi")
    assert files["totale"] == 1 and files["file"][0]["status"] == "skipped"

    assert call(port, "DELETE", f"/api/prove/{pid}")[0] == 200
    assert call(port, "GET", f"/api/prove/{pid}")[0] == 404


def test_folder_on_disk_stop_and_resume(server, tmp_path):
    prove, port = server
    source = tmp_path / "ingresso"
    source.mkdir()
    for i in range(40):
        _workbook(source / f"f{i:02}.xlsx", [["file", "valore"], [f"f{i}", i]])
    target = tmp_path / "uscita"
    assert call(port, "POST", "/api/prove", {"nome": "x", "ingresso": str(source), "uscita": str(source / "u")})[0] == 400
    _, info = call(port, "POST", "/api/prove", {"nome": "disco", "ingresso": str(source), "uscita": str(target)})
    pid = info["id"]
    assert call(port, "POST", f"/api/prove/{pid}/ferma")[0] == 409               # niente da fermare
    assert call(port, "POST", f"/api/prove/{pid}/avvia", {"worker": 1, "limite": 5})[0] == 200
    assert call(port, "POST", f"/api/prove/{pid}/avvia", {"worker": 1})[0] in (409, 200)
    status = _wait(port, pid)
    assert status["conteggi"]["done"] == 5 and status["conteggi"]["todo"] == 35
    call(port, "POST", f"/api/prove/{pid}/avvia", {"worker": 2})
    status = _wait(port, pid)
    assert status["conteggi"]["done"] == 40 and len(status["esecuzioni"]) == 2
    assert call(port, "DELETE", f"/api/prove/{pid}")[0] == 200
    assert len(list(target.glob("*.xlsx.md"))) == 40           # le cartelle sul disco restano


def test_images_are_shown_and_read(server, tmp_path, monkeypatch):
    """Conversione, immagini nel dettaglio, lettura con un lettore finto, trascrizione al posto dell'immagine."""
    from docx import Document
    from PIL import Image

    from siia43.tests.test_image_queue import text_image
    prove, port = server
    monkeypatch.delenv("SIIA43_GPU_PYTHON", raising=False)
    text_image(tmp_path / "t.png")
    Image.new("RGB", (120, 90), (200, 30, 30)).save(tmp_path / "f.png")
    d = Document()
    d.add_paragraph("Prima")
    d.add_picture(str(tmp_path / "f.png"))
    d.add_picture(str(tmp_path / "t.png"))
    d.save(tmp_path / "x.docx")
    pid = call(port, "POST", "/api/prove", {"nome": "immagini"})[1]["id"]
    call(port, "PUT", f"/api/prove/{pid}/carica?percorso=a/x.docx", (tmp_path / "x.docx").read_bytes(), raw=True)
    status, answer = call(port, "POST", f"/api/prove/{pid}/immagini", {})
    assert status == 400 and "GPU" in answer["errore"]
    call(port, "POST", f"/api/prove/{pid}/avvia", {"worker": 1})
    state = _wait(port, pid)
    assert state["immagini"]["statuses"]["todo"] == 2 and state["gpu"] is False

    fid = call(port, "GET", f"/api/prove/{pid}/file")[1]["file"][0]["id"]
    detail = call(port, "GET", f"/api/prove/{pid}/file/{fid}")[1]
    photo, text = detail["immagini"]                               # nell'ordine del documento
    assert photo["status"] == "todo" and photo["visibile"]
    assert f'src="/api/prove/{pid}/immagine/{photo["nome"]}"' in detail["html"]
    status, data = call(port, "GET", f"/api/prove/{pid}/immagine/{photo['nome']}")
    assert status == 200 and data == (tmp_path / "f.png").read_bytes()
    assert call(port, "GET", f"/api/prove/{pid}/immagine/{photo['nome']}", cookie=False)[0] == 403
    assert call(port, "GET", f"/api/prove/{pid}/immagine/{'0' * 64}.png")[0] == 404
    assert call(port, "GET", f"/api/prove/{pid}/immagine/..%2f_siia43%2fregistry.sqlite")[0] == 404

    monkeypatch.setenv("SIIA43_GPU_PYTHON", __import__("sys").executable)
    assert call(port, "POST", f"/api/prove/{pid}/immagini", {"modello": "siia43.tests.image_fakes:Fake"})[0] == 400
    prove.read_images(pid, "siia43.tests.image_fakes:Fake")
    time.sleep(0.5)
    state = _wait(port, pid)
    assert state["immagini"]["kinds"] == {"testo": 1, "immagine": 1}, state["righe"]
    detail = call(port, "GET", f"/api/prove/{pid}/file/{fid}")[1]
    assert "RELAZIONE ANNUALE 2026" in detail["html"] and text["nome"] not in detail["html"]
    assert [i["kind"] for i in detail["immagini"]] == ["immagine", "testo"]


def test_only_our_images_are_relinked():
    sha = "a" * 64
    html = render(f"![x](../_immagini/{sha}.png) ![y](http://altrove/_immagini/{sha}.png)", "/api/prove/001/immagine")
    assert f'src="/api/prove/001/immagine/{sha}.png"' in html and 'src="http://altrove' in html
