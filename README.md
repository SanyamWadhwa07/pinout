<p align="center">
  <img src="docs/assets/logo.svg" width="64" height="64" alt="Pinout logo">
</p>

<h1 align="center">Pinout</h1>

<p align="center">
  <strong>Ask a datasheet question. Get the number, the page, and the rows it is printed in.</strong><br>
  An agent that searches datasheet pages, looks at figures with a vision model,<br>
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

**DatasheetQA** covers 11 datasheets from Espressif, TI, Allegro, Bosch,
Infineon and onsemi ([eval/README.md](eval/README.md)):

- **dev**, 42 questions written from the PDFs (13 text, 21 table, 8 diagram; 8 need two
  datasheets), and the same 42 reworded. Retrieval and the gate were tuned on it, so its numbers
  are not held out.
- **test**, held out: 41 answerable questions, each from a linked forum thread, and 22 the
  datasheets cannot answer. Its hash was committed before anything was tuned or scored on it.
  A blind second labelling of 30 of its questions, by a separate model run that never saw the
  gold, agrees on whether each is answerable (30 of 30), on every answerable value (21 of 21)
  and on 8 of 9 reasons for unanswerable ones ([eval/README.md](eval/README.md)).
- **test2**, 40 answerable questions from other threads, for judging the changed search.

**Page recall@5**, the share of answers whose page is among the top 5 (no API calls;
`results/`). Version 0.1.1 ranked pages by page images (colSmol) and BM25. It tied baseline D on
dev, 0.75 each, then lost to it on test, 0.60 against 0.82, because forum questions are not
worded the way the tables are labelled, and on them the image vote pulled table pages down. The
search now ranks by BM25 and text vectors, and page images vote only where the text cannot be
read.

That change was tuned on dev and on dev reworded the way people ask. Test had prompted it, so
test can no longer judge it; **test2** can: 40 questions from other forum threads, written by a
separate model run that saw neither the search code nor any result, and committed after the new
search and before anything was scored on it.

| Retriever | test2, held out (40) | 95% CI | Pinout minus it, test2 | dev (42) | dev reworded (42) | test (41) |
|---|---|---|---|---|---|---|
| **Pinout** | **0.70** | 0.56 to 0.82 | | **0.82** | 0.56 | 0.77 (not held out) |
| BM25 alone | 0.61 | 0.46 to 0.75 | +0.09 (-0.06 to +0.24) | 0.74 | **0.61** | 0.80 |
| Pinout 0.1.1, colSmol + BM25 | 0.57 | 0.42 to 0.72 | +0.12 (-0.04 to +0.29) | 0.75 | 0.43 | 0.60 |
| D: [datasheet-rag](https://github.com/vaidehisingh12/datasheet-rag), Docling chunks, BM25 + bge, RRF | 0.55 | 0.40 to 0.70 | +0.15 (+0.00 to +0.30) | 0.75 | 0.49 | **0.82** |
| colSmol alone | 0.49 | 0.34 to 0.64 | +0.21 (+0.03 to +0.39) | 0.55 | 0.40 | 0.45 |
| A: text RAG, bge-small over 512-token chunks | 0.45 | 0.30 to 0.60 | +0.25 (+0.11 to +0.40) | 0.68 | 0.44 | 0.62 |

On test2 Pinout leads D, the strongest open datasheet retriever we know of, by 0.15, with an
interval that reaches zero; on test it still trails D by 0.05 (-0.15 to +0.05). Its leads over
BM25 alone and over its own 0.1.1 search are within noise on 40 questions. D's top 5 chunks
cover 4.6 pages on average on test2, so it is not searching a larger budget. `results/*/summary.md`
splits every score by question type.

The IRLZ44N is the weak spot: pypdfium2 decodes its text layer to control characters, so only
the datasheet's name and its page images can find those pages. Docling's parser does read that
text, and D finds more of them on every split. BM25 sees each datasheet's id in front of every
page, since a spec table rarely names its own part.

Baseline D is that repository's pipeline, ported in `bench/baseline_d.py` with its settings
and its chunker vendored unchanged (MIT): Docling with table structure and no OCR, the datasheet
name in front of each chunk, BM25 and bge-small fused by reciprocal rank fusion. Docling's parse
of the 434 pages took 77 minutes on 4 CPU threads, once, with other jobs sharing the CPU.

**Answer accuracy on dev, partial** (Pinout's agent, C, on the fixed 12-question dev subset;
`results/dev/`). The planner is gpt-oss-20b and the page reader qwen3.8-27b, both on Groq's free
tier, which allows each model 200,000 tokens in any 24 hours. Eight of the 12 questions have
run, all on the 0.1.1 search:

| System | Right | 95% CI | Tokens per question | Requests per question |
|---|---|---|---|---|
| C, gpt-oss-20b | 4/8 | [0.12, 0.88] | 12,754 | 5.1 |

Of the 4 wrong, 2 ran into the 24,000-token limit a question gets, and on 2 (t06, d07) Groq
rejected gpt-oss-20b's reply three tries in a row. Replaying those two drew four more
rejections, all for a missing tool call: three replies were empty and one was prose. The 4 right answers took 2,345,
5,226, 5,240 and 13,261 tokens. Token counts leave out attempts Groq rejected, which report
none, so the real cost is higher. Two of the right answers (b02, b09) had failed on rejected
attempts until the retry was fixed, and that fix was made on these same questions. With n = 8
the interval is wide; this says the agent works on this model, not how well.

**Test answers: in progress.** The held-out answer table (closed-book, baseline D,
Pinout and an oracle given the gold pages, all on one model) needs at least a million tokens:
C alone at 12,754 a question is about 800,000 for 63 questions. The Groq models Pinout uses
allow 200,000 a day each, so the table will take several days of quota and is not reported
yet.

Baseline D started over on 8 December. It had run on 52 of the 63 questions, and on 12 of them
(7 of the 11 unanswerable ones reached) Groq had rejected gpt-oss-20b's reply on every try. The
harness was partly to blame: D answered by tool call, and the answer schema mentioned
`search_pages`, a tool D does not have. On five dev questions given another part's excerpts, one
try each, tool calls gave no valid reply (three called `search_pages`) and strict JSON gave five,
all declining to answer. So D, the oracle and closed-book now reply in strict JSON, and all 63 D
questions run again; the first 52 rows are dropped and were never scored. C needs its tools,
which Groq does not combine with strict JSON, so it uses JSON only on the last of its three
tries. C will use the new search, which was changed after test's page recall was known, so its
test score will not be fully held out.

**Indexing on CPU** (i5-13500H, 8 of 16 threads, float32; embedding time per page):

| Page image, longest edge | Vectors per page | Seconds per page |
|---|---|---|
| 2048 px (the model's default) | 871 | 27.6 (measured while tests ran in parallel) |
| 1024 px | 341 | 10.0 |
| **512 px (used)** | **75** | **2.40** on 108 pages; 2.56 on 326 more, with another job running |

## How it works

<p align="center"><img src="docs/architecture.svg" width="860" alt="Pinout architecture: PDFs are indexed as text with BM25 and bge-small, and as page images with colSmol; the agent searches, reads pages with a vision model and computes with pint; an output validator sends it back unless every claim is printed on a page it read."></p>

1. **Ingest.** pypdfium2 renders each page to PNG at 2x and keeps its text layer and the box
   of every word on it.
2. **Visual index.** `vidore/colSmol-256M` through colpali-engine embeds each page as 75
   patch vectors, with the prompts the checkpoint was trained with (colpali-engine 0.3.11+
   sends different ones; see the model card).
3. **Hybrid search.** BM25 over the text layer and `bge-small-en-v1.5` over its 512-token
   chunks, fused with reciprocal rank fusion (k = 60). On a page whose text layer is missing or
   can't be decoded, MaxSim over the page's colSmol vectors votes in place of bge. Each hit carries the four lines of the page that share
   the most words with the query, with the lines around them, rebuilt from the word boxes; a
   number under a Min, Typ or Max heading is tagged, as in `40[typ]`. That costs about 150
   tokens a page where an image costs about 3,300.
4. **Agent.** Pydantic AI with three typed tools: `search_pages(query)`,
   `read_page(doc, page, question)`, which sends the page image to a vision model and returns
   a `Reading` (value, unit, conditions, table or figure), and `compute(expr)` for unit-safe
   math with pint. The question arrives with its own search results, so the agent often
   answers on its first turn; it looks at a page image only for a figure, a pinout or a page
   without a text layer.
5. **Typed answer and the gate.** The output is an `Answer` with a list of `Claim`s (value,
   unit, document, page, quote, column) and, when the datasheets don't answer, an `abstain`
   reason: `not_in_corpus`, `not_printed` or `typical_only`. The output validator raises
   `ModelRetry` unless every cited page was read in this run and prints the value as a number
   of its own (the 32 in ESP32 does not count), in a row sharing at least two words with the
   claim's quote, under the column the claim names. A typical value cited as a limit is sent
   back with a pointer to `typical_only`. On a page with no readable text layer, the value must
   be one the vision model read off that page in this run.
6. **Cited crops.** For each claim, Pinout finds the value among the page's word boxes,
   picks the occurrence whose row shares the most words with the claim's quote, and crops
   that row with four lines above it (usually the column headings) and two below. No model
   is involved.
7. **Free models with fallback.** `FallbackModel` chains free models and falls back on API
   errors, rate limits included, and on failed turns: an empty one, or a tool call Groq could
   not parse. Such a turn is first tried up to three times in all: the second
   try adds a reminder to call a tool, and gpt-oss's third drops the tools and asks for the answer
   as strict JSON. Planner: gpt-oss-120b, then qwen3.8-27b
   (both on Groq), then Gemini 3.5 Flash Lite. Page reader: qwen3.8-27b on Groq, the one free
   Groq model that takes images, then Gemini 3.8 Flash and 3.5 Flash. A Groq key alone or a
   Gemini key alone is enough. Groq calls wait out a rate limit rather than fail over. Every
   model call is cached in SQLite, so rerunning a question costs nothing.

## Limitations

- Page search misses the answer page for 30% of the answers in test2, and its lead there over
  BM25 alone is within noise.
- Indexing still embeds every page with colSmol, the slow step, though only pages without
  readable text use it.
- The planner still wanders on some questions: on gpt-oss-20b, 2 of 8 dev questions ran past
  24,000 tokens, where evaluation stops C and counts the question wrong.
- gpt-oss on Groq sometimes writes a tool call Groq cannot parse. Pinout tries a
  request up to three times in all, and gpt-oss's last try must answer as JSON from what it has
  found so far, which can be too early.
- The gate checks the number, its row and its column, not its sign or the answer's prose.
  Units are checked by `pinout verify` but not by the gate: a table can print the unit in a
  cell spanning several rows, away from the value's line.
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
  Exchange, esp32.com and Reddit refused automated access. One person set its gold answers,
  and the blind second labelling of 30 of them was a model run, not a second person: the two
  can share blind spots.
- No ViDoRe score: the smallest English ViDoRe V3 subset is 1,110 pages, about 45 minutes of
  embedding on this CPU, and at 512 px the score would not compare with the published one.
- No ST datasheets: st.com refuses scripted downloads.

## Reproduce

From a checkout:

```
uv run pinout eval retrieval --split dev          # page recall@5 for every retriever, no API calls
uv run --group bench python bench/baseline_d.py dev   # baseline D's rankings and chunks (Docling, slow once)
uv run pinout eval run D --split test             # one line per question in results/test/D.jsonl
uv run pinout eval run closed --split test        # also: A, B, C and oracle
uv run pinout eval run C --split dev --subset 12  # the fixed 12-question dev subset
uv run pinout eval relabel --split test           # docs/relabel.md, 30 questions to label blind
make eval                                         # rebuilds both summaries, no API calls
```

`pinout eval score` rebuilds `results/<split>/summary.md` from the raw answers without loading
a model or calling an API. A run stops at a rate limit its retries cannot wait out, such as a
daily cap, and resumes at that question when rerun. Any other failure is recorded with its
error and counts as wrong; delete its line and rerun to retry it. `--model` picks the one text
model a run uses (gpt-oss-120b by default; dev above used `groq:openai/gpt-oss-20b`), and each
result line records it.

Checks: `uv run ruff check . && uv run mypy && uv run pytest`.

The PDFs stay with their vendors; the repo ships only their URLs and hashes.
