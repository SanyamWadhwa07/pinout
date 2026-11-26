from pathlib import Path
from typing import Any, ClassVar

from starlette.testclient import TestClient

from pinout.web import AskRequest, build_app


class FakeLibrary:
    texts: ClassVar = {("esp32", 52): "IOH 40 mA"}


def client(tmp_path: Path, asked: list[AskRequest]) -> TestClient:
    (tmp_path / "esp32" / "pages").mkdir(parents=True)
    (tmp_path / "esp32" / "pages" / "0052.png").write_bytes(b"\x89PNG")

    async def ask(body: AskRequest) -> dict[str, Any]:
        asked.append(body)
        return {"answer": {"answer": "No.", "claims": []}, "steps": [], "requests": 3}

    return TestClient(build_app(FakeLibrary, tmp_path, ask))  # type: ignore[arg-type]


def test_home_page_and_page_images(tmp_path: Path) -> None:
    web = client(tmp_path, [])
    assert "Groq API key" in web.get("/").text
    assert web.get("/page/esp32/52.png").headers["content-type"] == "image/png"
    assert web.get("/page/esp32/9.png").status_code == 404


def test_ask_passes_the_visitors_keys(tmp_path: Path) -> None:
    asked: list[AskRequest] = []
    web = client(tmp_path, asked)
    body = {"question": "Can a pin drive 1.2 A?", "gemini_key": "g-key", "groq_key": ""}

    assert web.post("/api/ask", json=body).json()["requests"] == 3
    assert asked == [AskRequest(question="Can a pin drive 1.2 A?", gemini_key="g-key")]


def test_ask_needs_a_question_and_either_key(tmp_path: Path) -> None:
    asked: list[AskRequest] = []
    web = client(tmp_path, asked)
    assert web.post("/api/ask", json={"question": "?", "gemini_key": " "}).status_code == 400
    assert web.post("/api/ask", json={"question": "?"}).status_code == 400
    assert web.post("/api/ask", json={"question": " ", "groq_key": "q"}).status_code == 400
    assert asked == []
    assert web.post("/api/ask", json={"question": "?", "groq_key": "q"}).status_code == 200


def test_a_failed_run_shows_the_providers_error(tmp_path: Path) -> None:
    async def ask(body: AskRequest) -> dict[str, Any]:
        raise ExceptionGroup("All models failed", [ValueError("API key not valid")])

    web = TestClient(build_app(FakeLibrary, tmp_path, ask))  # type: ignore[arg-type]
    response = web.post("/api/ask", json={"question": "?", "gemini_key": "bad"})
    assert response.status_code == 502
    assert response.json() == {"error": "ValueError: API key not valid"}


def test_a_bad_request_gets_a_clear_400(tmp_path: Path) -> None:
    asked: list[AskRequest] = []
    web = client(tmp_path, asked)
    for body in ({"question": "?"}, {"groq_key": "q-key"}, {"question": 3, "groq_key": "k"}):
        response = web.post("/api/ask", json=body)
        assert response.status_code == 400
        assert isinstance(response.json()["error"], str)
    response = web.post("/api/ask", content=b"not json")
    assert response.status_code == 400
    assert isinstance(response.json()["error"], str)
    assert asked == []
