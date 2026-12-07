from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import torch
from conftest import WritePdf
from pydantic_ai.exceptions import UsageLimitExceeded

from pinout.cli import main


@pytest.mark.parametrize(
    "command", [[], ["ask"], ["check"], ["verify"], ["mcp"], ["web"], ["eval", "score"]]
)
def test_every_command_parses(command: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["pinout", *command, "--help"])
    with pytest.raises(SystemExit) as exit_:
        main()
    assert exit_.value.code == 0


def test_eval_run_needs_a_system(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["pinout", "eval", "run"])
    with pytest.raises(SystemExit) as exit_:
        main()
    assert exit_.value.code == 2


@pytest.mark.parametrize("command", [["ask", "Can a pin drive 1.2 A?"], ["eval", "run", "C"]])
def test_no_api_key_stops_before_loading_anything(
    command: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setenv("PINOUT_HOME", str(tmp_path))  # nor here
    (tmp_path / "eval").mkdir()
    (tmp_path / "eval" / "dev.jsonl").write_text("")
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("pinout.cli._library", lambda *_: pytest.fail("loaded the library"))
    monkeypatch.setattr("sys.argv", ["pinout", *command])
    with pytest.raises(SystemExit, match="GROQ_API_KEY or GEMINI_API_KEY"):
        main()


class FakeVisualIndex:
    embedded = 0

    def __init__(self, longest_edge: int) -> None:
        pass

    def embed_page(self, image: object) -> torch.Tensor:
        FakeVisualIndex.embedded += 1
        return torch.zeros(1, 2)


class FakeTextEmbedder:
    def embed_page(self, text: str) -> torch.Tensor:
        return torch.ones(1, 2)


def test_index_a_folder_of_pdfs_and_resume(
    write_pdf: WritePdf, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PINOUT_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("pinout.visual.VisualIndex", FakeVisualIndex)
    monkeypatch.setattr("pinout.textrag.TextEmbedder", FakeTextEmbedder)
    (tmp_path / "pdfs").mkdir()
    write_pdf(tmp_path / "pdfs" / "My Sensor v2.pdf", ["page one", "page two", "page three"])
    doc_dir = tmp_path / "home" / "index" / "my-sensor-v2"
    doc_dir.mkdir(parents=True)
    torch.save([torch.ones(1, 2)], doc_dir / "visual.partial.pt")  # stopped after page 1
    monkeypatch.setattr("sys.argv", ["pinout", "index", str(tmp_path / "pdfs")])

    main()

    assert FakeVisualIndex.embedded == 2
    embeddings = torch.load(doc_dir / "visual.pt")
    assert [float(e.sum()) for e in embeddings] == [2.0, 0.0, 0.0]
    assert not (doc_dir / "visual.partial.pt").exists()
    assert (doc_dir / "words.json").exists()
    assert len(torch.load(doc_dir / "text.pt")) == 3


def test_ask_before_indexing_says_what_to_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PINOUT_HOME", str(tmp_path))
    monkeypatch.setenv("GROQ_API_KEY", "a-key")
    monkeypatch.setattr("sys.argv", ["pinout", "ask", "Can a pin drive 1.2 A?"])
    with pytest.raises(SystemExit, match="run `pinout index` first"):
        main()


def test_ask_that_hits_the_request_cap_says_so_in_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def capped(*args: object) -> AsyncIterator[dict[str, object]]:
        raise UsageLimitExceeded("The next request would exceed the request_limit of 30")
        yield {}

    monkeypatch.setenv("PINOUT_HOME", str(tmp_path))
    monkeypatch.setenv("GROQ_API_KEY", "a-key")
    monkeypatch.setattr("pinout.cli._library", lambda *_: object())
    monkeypatch.setattr("pinout.agent.run_events", capped)
    monkeypatch.setattr("sys.argv", ["pinout", "ask", "Can a pin drive 1.2 A?"])
    with pytest.raises(SystemExit, match="Stopped after 30 model requests"):
        main()


def test_index_refuses_a_pdf_whose_id_clashes(
    write_pdf: WritePdf, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PINOUT_HOME", str(tmp_path / "home"))
    (tmp_path / "pdfs").mkdir()
    write_pdf(tmp_path / "pdfs" / "Motor Driver.pdf", ["a"])
    write_pdf(tmp_path / "pdfs" / "motor_driver.pdf", ["b"])
    monkeypatch.setattr("sys.argv", ["pinout", "index", str(tmp_path / "pdfs")])
    with pytest.raises(SystemExit, match="rename it"):
        main()
    (tmp_path / "pdfs" / "motor_driver.pdf").unlink()
    write_pdf(tmp_path / "pdfs" / "ESP32.pdf", ["c"])
    with pytest.raises(SystemExit, match="a datasheet Pinout ships with"):
        main()


def test_eval_outside_a_checkout_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["pinout", "eval", "score"])
    with pytest.raises(SystemExit, match="clone of the repository"):
        main()


def test_verify_checks_a_value_on_the_page_it_cites(
    write_pdf: WritePdf,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from pinout.ingest import ingest

    monkeypatch.setenv("PINOUT_HOME", str(tmp_path))
    write_pdf(tmp_path / "s.pdf", ["IOH source current 40 mA"])
    ingest(tmp_path / "s.pdf", tmp_path / "index" / "sensor")

    monkeypatch.setattr("sys.argv", ["pinout", "verify", "sensor", "1", "40", "mA"])
    main()
    assert "ok: sensor page 1 prints 40 mA" in capsys.readouterr().out
    assert (tmp_path / "crops" / "sensor-p1-40.png").exists()

    for args in (["41", "mA"], ["40", "A"]):
        monkeypatch.setattr("sys.argv", ["pinout", "verify", "sensor", "1", *args])
        with pytest.raises(SystemExit) as exit_:
            main()
        assert exit_.value.code == 1
    assert "does not print A with 40" in capsys.readouterr().out


def test_check_lists_each_part_s_cited_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from pinout.schema import Answer, Claim

    asked: list[str] = []

    def ask(question: str) -> Answer:
        asked.append(question)
        claim = Claim(value=1.5, unit="A", doc="drv8833", page=1, quote="1.5-A", column="max")
        return Answer(answer="The DRV8833 gives 1.5 A.", claims=[claim])

    monkeypatch.setenv("PINOUT_HOME", str(tmp_path))
    for doc in ("drv8833", "a4988"):
        (tmp_path / "index" / doc).mkdir(parents=True)
        (tmp_path / "index" / doc / "visual.pt").write_bytes(b"")
    monkeypatch.setattr("pinout.cli.ask", ask)
    monkeypatch.setattr("sys.argv", ["pinout", "check", "drv8833", "a4988", "output current"])
    main()

    assert "datasheet drv8833" in asked[0] and "datasheet a4988" in asked[0]
    out = capsys.readouterr().out
    assert "drv8833      1.5 A (max), p.1" in out
    assert "a4988        not found" in out

    monkeypatch.setattr("sys.argv", ["pinout", "check", "drv8833", "l298n", "output current"])
    with pytest.raises(SystemExit, match="'l298n' is not indexed"):
        main()
