import io
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, ClassVar

from PIL import Image
from starlette.testclient import TestClient

from pinout.schema import Answer
from pinout.web import AskRequest, build_app


class FakeLibrary:
    texts: ClassVar = {("esp32", 52): "IOH 40 mA"}


def client(tmp_path: Path, asked: list[AskRequest]) -> TestClient:
    (tmp_path / "esp32" / "pages").mkdir(parents=True)
    Image.new("RGB", (600, 800), "white").save(tmp_path / "esp32" / "pages" / "0052.png")
    (tmp_path / "esp32" / "words.json").write_text(
        json.dumps([[]] * 51 + [[["IOH", 20, 200, 60, 220], ["40", 400, 200, 420, 220]]])
    )

    async def ask(body: AskRequest) -> AsyncIterator[dict[str, Any]]:
        asked.append(body)
        yield {"type": "step", "text": 'search_pages({"query":"IOH"})'}
        yield {"type": "rejected", "text": "esp32 page 52 was not read in this run"}
        yield {"type": "answer", "answer": Answer(answer="No.", claims=[]), "requests": 3}

    return TestClient(build_app(FakeLibrary, tmp_path, ask), base_url="http://localhost")  # type: ignore[arg-type]


def events(response: Any) -> list[dict[str, Any]]:
    return [json.loads(line) for line in response.text.splitlines()]


def test_home_page_and_page_images(tmp_path: Path) -> None:
    web = client(tmp_path, [])
    assert "Groq API key" in web.get("/").text
    assert web.get("/page/esp32/52.png").headers["content-type"] == "image/png"
    assert web.get("/page/esp32/9.png").status_code == 404


def test_crop_of_a_cited_value(tmp_path: Path) -> None:
    web = client(tmp_path, [])
    crop = web.get("/crop/esp32/52.png", params={"value": "40", "quote": "IOH 40 mA"})
    assert crop.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(crop.content)).height < 800
    assert web.get("/crop/esp32/52.png").status_code == 400
    assert web.get("/crop/esp32/9.png?value=40").status_code == 404


def test_ask_streams_each_step_then_the_answer(tmp_path: Path) -> None:
    asked: list[AskRequest] = []
    web = client(tmp_path, asked)
    body = {"question": "Can a pin drive 1.2 A?", "gemini_key": "g-key", "groq_key": ""}

    response = web.post("/api/ask", json=body)

    assert response.headers["content-type"] == "application/x-ndjson"
    assert [e["type"] for e in events(response)] == ["step", "rejected", "answer"]
    assert events(response)[-1] == {
        "type": "answer",
        "answer": {"answer": "No.", "claims": [], "abstain": None},
        "requests": 3,
    }
    assert asked == [AskRequest(question="Can a pin drive 1.2 A?", gemini_key="g-key")]


def test_ask_needs_a_question_and_either_key(tmp_path: Path) -> None:
    asked: list[AskRequest] = []
    web = client(tmp_path, asked)
    assert web.post("/api/ask", json={"question": "?", "gemini_key": " "}).status_code == 400
    assert web.post("/api/ask", json={"question": "?"}).status_code == 400
    assert web.post("/api/ask", json={"question": " ", "groq_key": "q"}).status_code == 400
    assert asked == []
    assert web.post("/api/ask", json={"question": "?", "groq_key": "q"}).status_code == 200


def test_a_failed_run_ends_the_stream_with_the_providers_error(tmp_path: Path) -> None:
    async def ask(body: AskRequest) -> AsyncIterator[dict[str, Any]]:
        yield {"type": "step", "text": 'search_pages({"query":"IOH"})'}
        raise ExceptionGroup("All models failed", [ValueError("API key not valid")])

    web = TestClient(build_app(FakeLibrary, tmp_path, ask), base_url="http://localhost")  # type: ignore[arg-type]
    response = web.post("/api/ask", json={"question": "?", "gemini_key": "bad"})
    assert events(response)[-1] == {"type": "error", "text": "ValueError: API key not valid"}


def test_a_bad_request_gets_a_clear_400(tmp_path: Path) -> None:
    asked: list[AskRequest] = []
    web = client(tmp_path, asked)
    for body in ({"question": "?"}, {"groq_key": "q-key"}, {"question": 3, "groq_key": "k"}):
        response = web.post("/api/ask", json=body)
        assert response.status_code == 400
        assert isinstance(response.json()["error"], str)
    response = web.post(
        "/api/ask", content=b"not json", headers={"content-type": "application/json"}
    )
    assert response.status_code == 400
    assert isinstance(response.json()["error"], str)
    assert asked == []


def test_only_local_json_requests_are_served(tmp_path: Path) -> None:
    web = client(tmp_path, [])
    assert web.get("/", headers={"host": "evil.example"}).status_code == 400
    body = '{"question": "?", "groq_key": "q"}'
    plain = web.post("/api/ask", content=body, headers={"content-type": "text/plain"})
    assert plain.status_code == 415
