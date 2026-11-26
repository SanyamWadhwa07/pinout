from pathlib import Path

import pytest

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
    monkeypatch.setattr("pinout.cli._library", lambda: pytest.fail("loaded the library"))
    monkeypatch.setattr("sys.argv", ["pinout", *command])
    with pytest.raises(SystemExit, match="GROQ_API_KEY or GEMINI_API_KEY"):
        main()
