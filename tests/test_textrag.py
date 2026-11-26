from pinout.textrag import CHUNK_TOKENS, TextIndex


def test_chunks_stay_within_512_tokens_and_on_their_page() -> None:
    long_page = " ".join(f"word{i}" for i in range(900))
    index = TextIndex({("esp32", 52): "IOH high-level source current 40 mA", ("x", 1): long_page})

    assert [(c.doc, c.page) for c in index.chunks].count(("x", 1)) > 1
    for chunk in index.chunks:
        assert (
            len(index.tokenizer(chunk.text, add_special_tokens=False)["input_ids"]) <= CHUNK_TOKENS
        )
    assert index.search("GPIO source current", k=1)[0].doc == "esp32"
