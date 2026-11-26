# Pinout

**Ask a datasheet question, get the number and the page it is printed on.**

Pinout is an agentic RAG assistant for electronics datasheets. It searches page *images* with a
late-interaction retriever (colSmol, ColPali family) fused with BM25, reads the page it picked
with a vision model, does unit math with pint, and returns a typed answer. A Pydantic AI output
validator rejects any answer that cites a page the agent did not read or a value that page
does not print, and sends the agent back to look again.

```
$ pinout ask "Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?"
  > search_pages({"query":"ESP32 GPIO maximum source current datasheet"})
  > read_page({"doc":"esp32","page":52,"question":"High-level source current (VDD = 3.3 V, VOH >= 2.64 V, output drive strength set to the maximum)"})
  > compute({"expr":"1.2 A > 40 mA"})

No. An ESP32 GPIO is rated for at most 40 mA of high-level source current, far less than the
1.2 A the motor needs. [...] Use a motor driver with H-bridge, MOSFET, or relay driven by the GPIO.

  40 mA  (esp32 p.52)  "Table 5-3: High-level source current (VDD = 3.3 V, VOH >= 2.64 V, output drive strength set to the maximum)"

5 model requests, pages read: [('esp32', 52)]
```

That is a real run (26 Nov 2026, free tiers: gpt-oss-120b on Groq plans, Gemini 3.8 Flash reads
the page). Page 52 of the ESP32 datasheet is Table 5-3, DC Characteristics, where IOH is 40 mA.

**Status: milestone 1.** It answers the demo question with a checked citation. There is no
accuracy number yet; DatasheetQA and the text-RAG baseline come next.

## Measured so far

**Indexing on CPU** (i5-13500H, 8 of 16 threads, float32, one page at a time; time to embed
only, model already loaded):

| Page image, longest edge | Vectors per page | Seconds per page |
|---|---|---|
| 2048 px (the model's default) | 871 | 27.6 (measured while tests ran in parallel) |
| 1024 px | 341 | 10.0 |
| 768 px | 341 | 9.8 |
| **512 px (used)** | **75** | **2.4** |

All 108 pages (ESP32 78, DRV8833 30) index at **2.40 s/page** at 512 px.

**Retrieval on the demo pages** (rank of the page that holds the answer, out of 108):

| Query | colSmol alone | BM25 alone | Fused (RRF) |
|---|---|---|---|
| ESP32 GPIO maximum output source current per pin | 65 | 1 | 4 |
| GPIO pin high-level source current mA | 10 | 1 | 1 |
| DRV8833 maximum output current per H-bridge | 1 | 1 | 1 |
| motor driver continuous RMS output current | 3 | 1 | 1 |

At 512 px the visual index is weak on the dense ESP32 table page and BM25 carries the text
queries. Four queries on two documents is a smoke test, not an evaluation.

## How it works

1. **Ingest.** pypdfium2 renders each page to PNG at 2x and keeps its text layer.
2. **Visual index.** `vidore/colSmol-256M` through colpali-engine embeds each page as 75
   patch vectors. The prompts are set to the ones the checkpoint was trained with, since
   colpali-engine 0.3.11+ sends different ones (see the model card).
3. **Hybrid search.** MaxSim scores over the page vectors and BM25 over the text layer, fused
   with reciprocal rank fusion (k = 60). Each hit carries the 40-word window of the page that
   best matches the query, so the agent can tell which hit holds the number.
4. **Agent.** Pydantic AI with three typed tools: `search_pages(query)`,
   `read_page(doc, page, question)` which sends the page image to a vision model and returns
   a `Reading` (value, unit, conditions, table or figure), and `compute(expr)` for unit-safe
   math with pint.
5. **Typed answer and the gate.** The output is an `Answer` with a list of `Claim`s (value,
   unit, document, page, quote). The output validator raises `ModelRetry` unless every cited
   page was read in this run and the value is printed on it.
6. **Free models with fallback.** `FallbackModel` chains free models and falls back on API
   errors, rate limits included, and on empty turns. Planner: gpt-oss-120b, then qwen3.8-27b
   (both Groq), then Gemini 3.5 Flash Lite. Page reader: Gemini 3.8 Flash, 3.5 Flash, 3.5
   Flash Lite. Every call is cached in SQLite, so a rerun of the same question replays at no
   cost.

## Limitations

- The planner wanders. The same question took 3 tool calls in one run and 12 in another. A
  qwen3.8-27b planner re-read page 52 until it hit the 30-request cap.
- The gate checks the number against the page's text layer. A scanned page with no text
  layer can never pass it.
- The gate checks the number, not the quote or the unit.
- The answer's prose is not checked; only its claims are.
- 512 px is a speed trade. Retrieval at higher resolution has not been measured.

## Reproduce

```
uv sync
cp .env.example .env    # add free GEMINI_API_KEY and GROQ_API_KEY
uv run pinout fetch     # downloads the datasheets in datasheets.toml and checks SHA-256
uv run pinout index     # about 4.5 minutes on the CPU above
uv run pinout ask "Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?"
```

The PDFs stay with their vendors (Espressif, Texas Instruments). The repo ships only their URLs
and hashes.

Checks: `uv run ruff check . && uv run mypy && uv run pytest`.
