# Pinout

**Ask a datasheet question, get the number and the page it is printed on.**

Pinout is an agentic RAG assistant for electronics datasheets. It searches page *images* with
a late-interaction retriever (colSmol, ColPali family) fused with BM25, reads the page it picked
with a vision model, does unit math with pint, and returns a typed answer. A Pydantic AI output
validator rejects any answer that cites a page the agent did not read, or a value that page
does not print, and sends the agent back to look again.

<!-- Demo GIF goes here; docs/demo-video.md has the script. -->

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

A real run on free tiers: gpt-oss-120b on Groq plans, Gemini 3.8 Flash reads the page.

## Install

Python 3.12 and [uv](https://docs.astral.sh/uv/). Everything runs on CPU.

```
git clone <this repo> && cd pinout
uv sync
cp .env.example .env    # add a free GROQ_API_KEY (console.groq.com); GEMINI_API_KEY is optional
uv run pinout fetch     # downloads the 11 datasheets in datasheets.toml, checks SHA-256
uv run pinout index     # renders and embeds 434 pages, about 18 minutes on a laptop CPU
```

Then any of:

```
uv run pinout ask "What is the maximum gate threshold voltage of the IRLZ44N?"
uv run pinout web       # http://127.0.0.1:8000, each visitor brings their own key
claude mcp add pinout -- uv --directory /path/to/pinout run pinout mcp
```

`pinout mcp` gives a coding agent `search_pages` and `read_page`, which returns the page as an
image. The agent reads the page itself, so the server needs no API key.

## Results

**DatasheetQA** is 42 questions over 11 datasheets from Espressif, TI, Allegro, Bosch, Infineon
and onsemi: 13 text, 21 table and 8 diagram or pinout questions, 8 of them needing two
datasheets. Every answer lists each page that prints it, and a test checks each value against
the PDF's text layer. The IRLZ44N datasheet has no readable text layer (its fonts have no
Unicode map), so its values were checked by eye on the page images. With 42 questions, one
question moves a column by 2 to 13 points.

**Page recall@5**, the share of answers whose page is among the top 5 (no API calls;
`results/retrieval.jsonl`):

| Retriever | Text (13) | Table (21) | Diagram (8) | Two-doc (8) | No text layer (5) | All (42) |
|---|---|---|---|---|---|---|
| A: text RAG, bge-small over 512-token chunks | 0.77 | 0.50 | **1.00** | **0.56** | 0.10 | 0.68 |
| BM25 alone | 0.81 | 0.55 | 0.75 | 0.38 | 0.10 | 0.67 |
| colSmol alone | 0.77 | 0.43 | 0.50 | 0.38 | **0.50** | 0.55 |
| **B, C: Pinout hybrid** | **0.88** | **0.60** | 0.75 | 0.38 | **0.50** | **0.71** |

The hybrid beats text RAG overall, on text and table questions, and on pages with no text
layer. Text RAG is better on diagrams and two-datasheet questions; the figures in these PDFs
are vector drawings, so their labels are in the text layer too. The no-text-layer column rose
from 0.10 to 0.50 after a fix found on this set (BM25 now abstains on pages it cannot read),
so that gain is not a held-out result.

**Answer accuracy** for A (text RAG, one answer pass), B (Pinout retrieval, one pass over the
top 3 page images) and C (full Pinout) is **not measured yet**. The harness is built and
tested (`pinout eval run A|B|C`, then `make eval`); the three runs need an estimated 250 to
350 Gemini requests.

**Indexing on CPU** (i5-13500H, 8 of 16 threads, float32; embedding time per page):

| Page image, longest edge | Vectors per page | Seconds per page |
|---|---|---|
| 2048 px (the model's default) | 871 | 27.6 (measured while tests ran in parallel) |
| 1024 px | 341 | 10.0 |
| **512 px (used)** | **75** | **2.40** on 108 pages; 2.56 on 326 more, with another job running |

## How it works

<p align="center"><img src="docs/architecture.svg" width="860" alt="Pinout architecture: PDFs are indexed as page images with colSmol and as text with BM25; the agent searches, reads pages with a vision model and computes with pint; an output validator sends it back unless every claim is printed on a page it read."></p>

1. **Ingest.** pypdfium2 renders each page to PNG at 2x and keeps its text layer.
2. **Visual index.** `vidore/colSmol-256M` through colpali-engine embeds each page as 75
   patch vectors, with the prompts the checkpoint was trained with (colpali-engine 0.3.11+
   sends different ones; see the model card).
3. **Hybrid search.** MaxSim over the page vectors and BM25 over the text layer, fused with
   reciprocal rank fusion (k = 60). On a page with no readable text layer BM25 abstains and
   the visual vote counts for both. Each hit carries the window of the page that best matches
   the query, so the agent can tell which hit holds the number.
4. **Agent.** Pydantic AI with three typed tools: `search_pages(query)`,
   `read_page(doc, page, question)`, which sends the page image to a vision model and returns
   a `Reading` (value, unit, conditions, table or figure), and `compute(expr)` for unit-safe
   math with pint.
5. **Typed answer and the gate.** The output is an `Answer` with a list of `Claim`s (value,
   unit, document, page, quote). The output validator raises `ModelRetry` unless every cited
   page was read in this run and its value is printed there. On a page with no readable text
   layer, the value must be one the vision model read off that page in this run.
6. **Free models with fallback.** `FallbackModel` chains free models and falls back on API
   errors, rate limits included, and on empty turns. Planner: gpt-oss-120b, then qwen3.8-27b
   (both on Groq), then Gemini 3.5 Flash Lite. Page reader: qwen3.8-27b on Groq, the one free
   Groq model that takes images, then Gemini 3.8 Flash and 3.5 Flash. A Groq key alone or a
   Gemini key alone is enough. Groq calls wait out a rate limit rather than fail over. Every
   model call is cached in SQLite, so rerunning a question costs nothing.

## Limitations

- The planner wanders: the demo question took 3 tool calls in one run and 12 in another. With
  qwen3.8-27b as the planner it re-read one page until it hit the 30-request cap.
- The gate checks the number, not the quote, the unit or the answer's prose.
- On a page with no text layer the gate trusts the vision model's reading of that page, which
  is weaker than matching printed text.
- 512 px is a speed trade: colSmol alone finds the answer page for only 55% of questions.
- DatasheetQA is 42 questions written by one person, and the retrieval fix above was found on
  it. Read the numbers as a smoke test, not a benchmark.
- No ST datasheets: st.com refuses scripted downloads.

## Reproduce

```
uv run pinout eval retrieval    # page recall@5 for every retriever, no API calls
uv run pinout eval run A        # one line per question in results/A.jsonl; resumes
uv run pinout eval run B
uv run pinout eval run C
make eval                       # or: uv run pinout eval score
```

`make eval` rebuilds `results/summary.md` from the raw answers in `results/` without loading a
model or calling an API. A question that fails, on a rate limit say, is recorded with its
error and counts as wrong; delete its line and rerun to retry it.

Checks: `uv run ruff check . && uv run mypy && uv run pytest`.

The PDFs stay with their vendors; the repo ships only their URLs and hashes.
