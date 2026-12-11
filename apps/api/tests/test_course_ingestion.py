import json
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import select

from interviewops import storage
from interviewops.db import Candidate, Record, transaction, uid
from interviewops.main import app
from interviewops.retrieval import COURSE_COLLECTION, extract, ingest
from test_workflows import drain


def pdf_with_text(message, *, page_count=1):
    output = BytesIO()
    writer = PdfWriter()
    for _ in range(page_count - 1):
        writer.add_blank_page(width=400, height=300)
    page = writer.add_blank_page(width=400, height=300)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 10 200 Td ({message}) Tj ET".encode())
    page[NameObject("/Contents")] = stream
    writer.write(output)
    return output.getvalue()


def upload(client, paths, contents):
    return client.post(
        "/documents/course-folder",
        data={"paths": paths},
        files=[("files", ("upload", content)) for content in contents],
    )


def test_folder_ingestion_preserves_module_and_page(client):
    pdf_path = "AI Engineering/04 Retrieval/lesson.pdf"
    text_path = "AI Engineering/05 Evaluation/lesson.txt"
    pdf = pdf_with_text("Judged coverage is measured using a held out question set.")
    response = upload(client, [pdf_path, text_path], [pdf, b"Score factual accuracy against verified answers."])
    assert response.status_code == 202, response.text
    drain()
    runs = [client.get(f"/runs/{run['id']}").json() for run in response.json()["runs"]]
    assert all(run["status"] == "completed" for run in runs), runs
    assert len({run["result"]["document_id"] for run in runs}) == 2

    query = {"course_only": True, "question": "What is judged coverage in 04 Retrieval?"}
    result = client.post("/evidence/chat/stream", json=query)
    answer = json.loads(result.text.splitlines()[-1])["result"]
    assert "held out question set" in answer["answer"]
    [citation] = answer["citations"]
    assert answer["source_labels"][citation] == f"{pdf_path} · Page 1"
    source = client.get(f"/sources/{citation}").json()
    assert source["collection"] == "course-reference"
    assert source["source"]["page"] == 1
    assert source["source"]["path"] == pdf_path

    repeated = upload(client, [pdf_path], [pdf]).json()["runs"][0]
    drain()
    assert client.get(f"/runs/{repeated['id']}").json()["result"] == runs[0]["result"]


def test_course_search_excludes_personal_and_other_users_material(client):
    owner = client.get("/auth/me").json()["id"]
    other = uid()
    with transaction() as db:
        db.add(Candidate(id=other, name="Other candidate", email="course-other@example.test"))
    ingest(owner, "personal.txt", b"Goldenfilter is my personal project.")
    ingest(other, "Other/private.txt", b"Goldenfilter private notes.", collection=COURSE_COLLECTION)
    reply = client.post("/evidence/chat", json={"question": "Goldenfilter", "course_only": True})
    assert reply.status_code == 200
    assert not reply.json()["citations"]
    assert "No matching course passages" in reply.json()["answer"]


def test_invalid_folder_paths_and_unowned_access(client):
    with TestClient(app) as anonymous:
        assert upload(anonymous, ["Course/a.txt"], [b"text"]).status_code == 401
    for path in ("/Course/a.txt", "Course/../a.txt", "C:/Course/a.txt", "Course/a.exe"):
        assert upload(client, ["Course/ok.txt", path], [b"ok", b"bad"]).status_code == 422
    assert upload(client, ["Course/ok.txt", "Course/ok.txt"], [b"one", b"two"]).status_code == 422
    assert upload(client, ["Course/ok.txt"], [b""]).status_code == 413
    with transaction() as db:
        assert not db.scalars(select(Record).where(Record.data["collection"].as_string() == "course-reference")).all()


def test_bad_pdf_does_not_block_other_files(client):
    response = upload(client, ["Course/invalid.pdf", "Course/good.md"], [b"not a PDF", b"Course content."])
    assert response.status_code == 202
    drain()
    runs = [client.get(f"/runs/{run['id']}").json() for run in response.json()["runs"]]
    assert [run["status"] for run in runs] == ["failed", "completed"]
    assert runs[0]["error"].startswith("This PDF could not be read.")
    assert storage.get(runs[0]["object_key"]) == b"not a PDF"



def test_pdf_page_limit_and_null_text_extraction(monkeypatch):
    original = PageObject.extract_text

    def extract_with_null_characters(page):
        return "\x00" + original(page) + "\x00"

    monkeypatch.setattr(PageObject, "extract_text", extract_with_null_characters)
    pages = extract(pdf_with_text("Final lesson", page_count=250), "course.pdf")
    assert pages[-1] == ("Final lesson", {"page": 250})
    assert pages[0] == ("", {"page": 1})
    with pytest.raises(ValueError, match="250 pages"):
        extract(pdf_with_text("Final lesson", page_count=251), "course.pdf")
