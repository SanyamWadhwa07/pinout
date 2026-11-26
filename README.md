<p align="center">
  <img src="docs/assets/logo.svg" width="64" height="64" alt="Pinout logo">
</p>

<h1 align="center">Pinout</h1>

<p align="center">
  <strong>Ask a datasheet question. Get the number, the page, and the rows it is printed in.</strong><br>
  An agent that searches datasheet pages as images, reads them with a vision model,<br>
  and refuses to cite a number the page does not print.
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#use">Use</a> ·
  <a href="#results">Results</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#limitations">Limitations</a>
</p>

<p align="center">
  <a href="https://github.com/SanyamWadhwa07/pinout/actions/workflows/test.yml"><img src="https://github.com/SanyamWadhwa07/pinout/actions/workflows/test.yml/badge.svg" alt="tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0b6b47" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.12-0b6b47" alt="Python 3.12">
  <img src="https://img.shields.io/badge/runs_on-a_laptop_CPU_·_free_API_tiers-0b6b47" alt="Runs on a laptop CPU and free API tiers">
</p>

<p align="center">
  <img src="docs/assets/answer.png" width="720" alt="Pinout's web app answering 'Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?': No, with 40 mA cited to ESP32 datasheet page 52 and 1200 mA to page 51, each shown as a crop of the datasheet table with the value boxed">
</p>

You need one number from a 70-page datasheet, and it sits in a table row with a footnote and a
test condition. A chatbot will give you a number; it will not show you where it got it, and
sometimes it made it up.

Pinout answers with every value cited to its datasheet and page, and shows you the rows it is
printed in, cut from the page with the value boxed. An output validator checks each value
against the page before you see it: if the agent cites a page it did not read, or a number that
page does not print, the answer goes back and the agent looks again.

## Install

```
uv tool install git+https://github.com/SanyamWadhwa07/pinout && pinout index
```

That installs the `pinout` command with [uv](https://docs.astral.sh/uv/), then downloads the
11 datasheets it comes set up for (ESP32, DRV8833, A4988, BME280, INA219, IRLZ44N, LM358,
NE555, P2N2222A, 74HC595, ULN2003A) from their vendors, checks each file's SHA-256, and indexes
their 434 pages: about 18 minutes on a laptop CPU, once. Stop it any time; rerunning resumes.

Then give it a free [Groq API key](https://console.groq.com/keys), in your environment or in
`~/.pinout/.env`:

```
GROQ_API_KEY=gsk_...
```

A Gemini key (`GEMINI_API_KEY`) works too, alone or as a fallback. Everything Pinout stores
lives in `~/.pinout`; set `PINOUT_HOME` to put it elsewhere.

## Use

```
pinout ask "Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?"
pinout web                      # http://127.0.0.1:8000, each visitor brings their own key
pinout index ~/datasheets       # add your own PDFs
claude mcp add pinout -- pinout mcp
```

`pinout ask` prints each step as it happens, including each time the gate sends the answer
back, and saves a crop for every cited value:

```
$ pinout ask "Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?"
  > search_pages({"query":"ESP32 GPIO pin maximum output current spec"})
  [... 3 more searches and 5 page reads ...]
  > search_pages({"query":"A4988 motor driver maximum output current continuous"})
  > compute({"expr":"1.2 A > 40 mA"})
  ! the gate sent the answer back:
    a4988 page 2 was not read in this run; call read_page on it first.
  > read_page({"doc":"a4988","page":2,"question":"What is the absolute maximum output current rating (IOUT) listed? State the value and unit exactly."})

No. An ESP32 GPIO can safely source/sink only about 40 mA per pin (with ~1200 mA total across
all IOs), but your motor needs 1.2 A — roughly 30x too much — which would damage the pin. Use a
motor driver (e.g., the A4988, rated up to ±2 A output) and drive its control inputs from the
GPIO instead of the motor.

  40 mA  (esp32 p.52)  "High-level source current (VDD1 = 3.3 V, VOH >= 2.64 V, output drive strength set to the maximum) VDD3P3_CPU power domain 1,2 — 40 — mA"
      ~/.pinout/crops/esp32-p52-40.png
  1200 mA  (esp32 p.51)  "Ioutput1 Cumulative IO output current — 1200 mA"
      ~/.pinout/crops/esp32-p51-1200.png
  2 A  (a4988 p.2)  "ABSOLUTE MAXIMUM RATINGS: Output Current IOUT ±2 A"
      ~/.pinout/crops/a4988-p2-2.png

16 model requests, pages read: [('a4988', 1), ('a4988', 2), ('esp32', 51), ('esp32', 52)]
```

That run was on free Groq models (qwen3.8-27b planned and read the pages), replayed here from
the cache; [docs/demo-transcript.md](docs/demo-transcript.md) has every step and the timing.

**Your own datasheets.** `pinout index <folder>` indexes every PDF in it under an id made from
its file name (`My Sensor v2.pdf` becomes `my-sensor-v2`), showing seconds per page and time
left, and saving every 10 pages so a stopped run resumes. `ask`, `web` and `mcp` then search
them alongside the others.

**In a coding agent.** `pinout mcp` serves `search_pages`, `read_page`, which returns the page
as an image, and `cite`, which returns the crop for a value. The agent reads the page itself, so
the server needs no API key.

**From a checkout**, for development or to rerun the evaluation:

```
git clone https://github.com/SanyamWadhwa07/pinout && cd pinout
uv sync
uv run pinout index
```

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

**Answer accuracy: in progress.** Three systems answer on Groq's free tier, which allows
200,000 tokens a day, so the runs resume once a day until they finish:

- **A**, text RAG: the top 5 bge-small chunks, one answer pass by qwen3.8-27b. All 42 questions.
- **B**, Pinout's retrieval without the agent: the top 3 page images, one pass by qwen3.8-27b.
  All 42 questions.
- **C**, full Pinout: gpt-oss-120b plans, qwen3.8-27b reads pages. The demo question cost
  about 50,000 tokens against about 3,400 for an A question, so C runs on 12 questions drawn
  by type in proportion to the set with a fixed seed (`pinout eval run C --subset 12`), and
  is compared with A and B on the same 12.

So far (`results/summary.md`, rebuilt by `make eval`):

| System | Text | Table | Diagram | Two-doc | No text layer | All | Unsupported claims | Calls per question |
|---|---|---|---|---|---|---|---|---|
| A | 3/4 | - | - | - | - | 3/4 | 2/8 | 1.0 |

B and C have not started. A correct answer cites every gold value, after unit conversion,
within 2%. An unsupported claim is one whose value is not printed on the page it cites,
counted over claims citing pages with a readable text layer.

**Indexing on CPU** (i5-13500H, 8 of 16 threads, float32; embedding time per page):

| Page image, longest edge | Vectors per page | Seconds per page |
|---|---|---|
| 2048 px (the model's default) | 871 | 27.6 (measured while tests ran in parallel) |
| 1024 px | 341 | 10.0 |
| **512 px (used)** | **75** | **2.40** on 108 pages; 2.56 on 326 more, with another job running |

## How it works

<p align="center"><img src="docs/architecture.svg" width="860" alt="Pinout architecture: PDFs are indexed as page images with colSmol and as text with BM25; the agent searches, reads pages with a vision model and computes with pint; an output validator sends it back unless every claim is printed on a page it read."></p>

1. **Ingest.** pypdfium2 renders each page to PNG at 2x and keeps its text layer and the box
   of every word on it.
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
6. **Cited crops.** For each claim, Pinout finds the value among the page's word boxes,
   picks the occurrence whose row shares the most words with the claim's quote, and crops
   that row with four lines above it (usually the column headings) and two below. No model
   is involved.
7. **Free models with fallback.** `FallbackModel` chains free models and falls back on API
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
  is weaker than matching printed text. Such a page, or a rotated one, gets the whole page
  instead of a crop.
- A crop is a band of rows around the value, not a detected table: a tall table header can
  fall outside it, and when a value is printed several times on a page with similar rows, the
  crop can box the wrong one.
- 512 px is a speed trade: colSmol alone finds the answer page for only 55% of questions.
- DatasheetQA is 42 questions written by one person, and the retrieval fix above was found on
  it. Read the numbers as a smoke test, not a benchmark. No ViDoRe score: the smallest English
  ViDoRe V3 subset is 1,110 pages, about 45 minutes of embedding on this CPU, and at 512 px
  the score would not compare with the published one.
- No ST datasheets: st.com refuses scripted downloads.

## Reproduce

```
uv run pinout eval retrieval      # page recall@5 for every retriever, no API calls
uv run pinout eval run A          # one line per question in results/A.jsonl; resumes
uv run pinout eval run B
uv run pinout eval run C --subset 12
make eval                         # or: uv run pinout eval score
```

`make eval` rebuilds `results/summary.md` from the raw answers in `results/` without loading a
model or calling an API. A run stops at a rate limit its retries cannot wait out, such as a
daily cap, and resumes at that question when rerun. Any other failure is recorded with its
error and counts as wrong; delete its line and rerun to retry it.

Checks: `uv run ruff check . && uv run mypy && uv run pytest`.

The PDFs stay with their vendors; the repo ships only their URLs and hashes.
