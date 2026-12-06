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

A Gemini key (`GEMINI_API_KEY`) works too, alone or as a fallback. Pinout also reads a `.env`
in the folder you run it from. Everything it stores lives in `~/.pinout`; set `PINOUT_HOME` to
put it elsewhere. If your shell can't find `pinout` after the install, run
`uv tool update-shell` and open a new terminal.

## Use

```
pinout ask "Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?"
pinout check drv8833 a4988 "maximum output current"   # two parts, one spec, both cited
pinout verify esp32 52 40 mA --column max   # is 40 mA on page 52, and is it a max?
pinout web                      # http://127.0.0.1:8000, each visitor brings their own key
pinout index ~/datasheets       # add your own PDFs
claude mcp add pinout -- pinout mcp
```

`pinout verify` checks any claim, one from another tool or your own reading, against the page
it cites: whether the page prints the value, under which of the Min, Typ and Max headings, and
with which unit. It saves the crop either way and exits 1 on a problem:

```
$ pinout verify esp32 52 40 mA --column max --quote "High-level source current"
  ! esp32 page 52 prints 40 under Typ, not max; set column to typ. A typical value is no limit: if the question needs one, abstain typical_only.
  ~/.pinout/crops/esp32-p52-40.png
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
as an image, `verify`, which checks a value's column and unit against the page, and `cite`,
which returns the crop for a value. The agent reads the page itself, so those need no API key.
With `GROQ_API_KEY` set in the server's environment it also serves `answer`, Pinout's own
gated agent. Without installing anything first:

```
claude mcp add pinout -- uvx --from git+https://github.com/SanyamWadhwa07/pinout pinout mcp
```

<!-- mcp-name: io.github.sanyamwadhwa07/pinout -->

**From a checkout**, for development or to rerun the evaluation:

```
git clone https://github.com/SanyamWadhwa07/pinout && cd pinout
uv sync
uv run pinout index
```

## Results

**DatasheetQA** has two splits over the same 11 datasheets from Espressif, TI, Allegro, Bosch,
Infineon and onsemi ([eval/README.md](eval/README.md)):

- **dev**, 42 questions written from the PDFs (13 text, 21 table, 8 diagram; 8 need two
  datasheets). Retrieval and the gate were tuned on it, so its numbers are not held out.
- **test**, held out: 41 answerable questions, each from a linked forum thread, and 22 the
  datasheets cannot answer. Its hash was committed before anything was tuned or scored on it.
  No system has been scored on it yet.

**Page recall@5 on dev**, the share of answers whose page is among the top 5 (no API calls;
`results/dev/`). With 42 questions, one question moves the All column by 2 points:

| Retriever | Text (13) | Table (21) | Diagram (8) | Two-doc (8) | Unread by pdfium (5) | All (42) | 95% CI |
|---|---|---|---|---|---|---|---|
| D: [datasheet-rag](https://github.com/vaidehisingh12/datasheet-rag), Docling chunks, BM25 + bge, RRF | 0.88 | **0.76** | 0.50 | **0.69** | **0.70** | 0.75 | 0.63 to 0.86 |
| A: text RAG, bge-small over 512-token chunks | 0.77 | 0.50 | 1.00 | 0.56 | 0.10 | 0.68 | 0.55 to 0.81 |
| BM25 alone | 0.88 | 0.64 | 0.75 | 0.38 | 0.30 | 0.74 | 0.62 to 0.86 |
| colSmol alone | 0.77 | 0.43 | 0.50 | 0.38 | 0.50 | 0.55 | 0.40 to 0.69 |
| **B, C: Pinout hybrid** | 0.88 | 0.67 | 0.75 | 0.56 | 0.50 | **0.75** | 0.62 to 0.87 |

Pinout ties baseline D, the strongest open datasheet retriever we know of: 0.75 each, a paired
difference of +0.00 (95% CI -0.15 to +0.15). D finds more table and two-datasheet pages; Pinout
finds more diagram pages. D's top 5 chunks cover 4.3 pages on average, so it is not searching a
larger budget. Pinout's leads over text RAG, +0.07 (-0.10 to +0.25), and over BM25 alone, +0.01
(-0.14 to +0.15), are within noise on 42 questions; only its lead over colSmol alone, +0.20
(+0.08 to +0.33), is clear.

The fifth column is the IRLZ44N, whose text layer pypdfium2 decodes to control characters, so
Pinout's BM25 skips those pages and only page images find them. Docling's own PDF parser reads
that text, which is why D scores 0.70 there against Pinout's 0.50. BM25 sees each datasheet's id in front of
every page, since a spec table rarely names its own part. Routing a query to the datasheet it
names was tried and dropped: it scored 0.726 against 0.750 without it.

Baseline D is that repository's pipeline, ported in `bench/baseline_d.py` with its settings
and its chunker vendored unchanged (MIT): Docling with table structure and no OCR, the datasheet
name in front of each chunk, BM25 and bge-small fused by reciprocal rank fusion. Docling's parse
of the 434 pages took 77 minutes on 4 CPU threads, once, with other jobs sharing the CPU.

**Answer accuracy: not measured yet.** Systems A (text RAG, one answer pass), B (Pinout's
retrieval, one pass over the top 3 page images) and C (full Pinout) run on Groq's free tier,
200,000 tokens a day. A answered 4 of the 42 dev questions (3 correct) before those runs were
stopped to keep the daily quota for the test split.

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
   reciprocal rank fusion (k = 60). On a page whose text layer pypdfium2 can't decode, BM25 abstains and
   the visual vote counts for both. Each hit carries the window of the page that best matches
   the query, so the agent can tell which hit holds the number.
4. **Agent.** Pydantic AI with three typed tools: `search_pages(query)`,
   `read_page(doc, page, question)`, which sends the page image to a vision model and returns
   a `Reading` (value, unit, conditions, table or figure), and `compute(expr)` for unit-safe
   math with pint.
5. **Typed answer and the gate.** The output is an `Answer` with a list of `Claim`s (value,
   unit, document, page, quote). The output validator raises `ModelRetry` unless every cited
   page was read in this run and prints the value as a number of its own (the 32 in ESP32
   does not count), in a row sharing at least two words with the claim's quote. On a page with
   no readable text layer, the value must be one the vision model read off that page in this
   run.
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

- The planner wanders. The demo question took 3 tool calls in one run and 12 in another, and
  in review both of two fresh live questions hit the 30-request cap without an answer (since
  then, asking the reader the same thing about the same page again costs no request).
- The gate checks the number and its row, not its sign, its unit, or which column (minimum,
  typical or maximum) it sits in, and not the answer's prose. It also rejects any answer
  without a claim, so it cannot yet say "the datasheet doesn't state this".
- On a page with no text layer the gate trusts the vision model's reading of that page, which
  is weaker than matching printed text. Such a page, or a rotated one, gets the whole page
  instead of a crop.
- A crop is a band of rows around the value, not a detected table: a tall table header can
  fall outside it, and when a value is printed several times on a page with similar rows, the
  crop can box the wrong one.
- The model-call cache is shared: in `pinout web`, a visitor asking a question already asked
  on this machine gets the cached answer, whatever key they give.
- 512 px is a speed trade: colSmol alone finds the answer page for only 55% of dev questions.
- The test split's questions all come from forum.arduino.cc and the EEVblog forum; Stack
  Exchange, esp32.com and Reddit refused automated access. One person set its gold answers;
  30 of them are in `docs/relabel.md` for a blind second labelling.
- No ViDoRe score: the smallest English ViDoRe V3 subset is 1,110 pages, about 45 minutes of
  embedding on this CPU, and at 512 px the score would not compare with the published one.
- No ST datasheets: st.com refuses scripted downloads.

## Reproduce

From a checkout:

```
uv run pinout eval retrieval --split dev          # page recall@5 for every retriever, no API calls
uv run --group bench python bench/baseline_d.py dev   # baseline D's rankings (Docling, slow once)
uv run pinout eval run A --split test             # one line per question in results/test/A.jsonl
uv run pinout eval run C --split dev --subset 12  # the fixed 12-question dev subset
uv run pinout eval relabel --split test           # docs/relabel.md, 30 questions to label blind
make eval                                         # rebuilds both summaries, no API calls
```

`pinout eval score` rebuilds `results/<split>/summary.md` from the raw answers without loading
a model or calling an API. A run stops at a rate limit its retries cannot wait out, such as a
daily cap, and resumes at that question when rerun. Any other failure is recorded with its
error and counts as wrong; delete its line and rerun to retry it.

Checks: `uv run ruff check . && uv run mypy && uv run pytest`.

The PDFs stay with their vendors; the repo ships only their URLs and hashes.
