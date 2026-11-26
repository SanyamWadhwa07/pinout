from pathlib import Path

import pytest
import torch
from conftest import WritePdf

from pinout.cli import main


@pytest.mark.parametrize("command", [[], ["ask"], ["mcp"], ["web"], ["eval", "score"]])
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


def test_index_a_folder_of_pdfs_and_resume(
    write_pdf: WritePdf, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("pinout.visual.VisualIndex", FakeVisualIndex)
    (tmp_path / "pdfs").mkdir()
    write_pdf(tmp_path / "pdfs" / "My Sensor v2.pdf", ["page one", "page two", "page three"])
    doc_dir = tmp_path / "data" / "index" / "my-sensor-v2"
    doc_dir.mkdir(parents=True)
    torch.save([torch.ones(1, 2)], doc_dir / "visual.partial.pt")  # stopped after page 1
    monkeypatch.setattr("sys.argv", ["pinout", "index", "pdfs"])

    main()

    assert FakeVisualIndex.embedded == 2
    embeddings = torch.load(doc_dir / "visual.pt")
    assert [float(e.sum()) for e in embeddings] == [2.0, 0.0, 0.0]
    assert not (doc_dir / "visual.partial.pt").exists()
    assert (doc_dir / "words.json").exists()
