# Launch post drafts

Drafts for the user to edit and approve. Nothing here has been posted. Every number comes from
`results/<split>/summary.md` or the README. The answer-accuracy runs are still in progress on the free
tier: rerun `make eval` and check every figure below against it before posting.

## r/esp32

**Title:** I built a free tool that answers datasheet questions with the page number the value
is printed on

I kept losing time digging through the ESP32 datasheet for one number, then double-checking I
had the right row of the right table. So I built Pinout: you ask a question in plain English and
it answers with the value, the datasheet, and the page it is printed on.

Asked "Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?", it searched the datasheets,
read page 52 of the ESP32 datasheet (Table 5-3, IOH = 40 mA) and page 51 (1200 mA cumulative
across all IOs), and said no: use a motor driver. Each number came with its page.

How it works, briefly:

- It searches page images, not just extracted text, so tables and pinout diagrams stay intact.
- A vision model reads the page it picked.
- It refuses to answer with a number it did not read on a page in that same run.
- Each number comes with a crop of the table rows it is printed in, value boxed, so checking
  it takes a glance.

It runs on free API tiers (one Groq key is enough) and a laptop CPU. It comes set up for 11
datasheets (ESP32, DRV8833, A4988, BME280, INA219, IRLZ44N, LM358, NE555, P2N2222A, 74HC595,
ULN2003A) and you can add your own.

Limits, honestly: it is slow on free tiers (the demo question took 16 model calls and about
8 minutes, most of it waiting on the rate limit). On my 42 development questions, the page an
answer is printed on is in its top 5 search results 75% of the time, against 68% for plain text
RAG, a gap that 42 questions can't tell from noise. A held-out test set of 63 questions from
forum threads is frozen, and its numbers will be in the README.

Code and test set: https://github.com/SanyamWadhwa07/pinout. Feedback welcome, especially questions it gets wrong.

## r/arduino

**Title:** Free assistant that answers "can this pin drive that?" from the actual datasheets,
with page numbers

Most "can I drive X from pin Y" answers online skip the datasheet. Pinout reads it: ask a
question and it finds the page, reads the table, does the unit math in code (1.2 A against
40 mA, not in its head), and cites every number with its page and a crop of the rows it is
printed in, so you can check it in ten seconds.

It also runs as an MCP server, so Claude Code or another coding agent can look things up in
your datasheets while it writes your firmware.

Free API tiers, CPU only, MIT licensed: https://github.com/SanyamWadhwa07/pinout. If it gets one of your questions wrong, the issue
template asks for the page the right answer is on, and that question goes into the test set.

## Hackaday tip

**Subject:** Pinout: datasheet Q&A that cites the page, and refuses numbers it did not read

Pinout is an open-source assistant for electronics datasheets. It searches pages by
BM25 and text vectors, and by page image (colSmol, ColPali family) where the text cannot be
read, looks at figures with a free vision model, does unit-safe arithmetic with pint, and returns typed claims. A
validator rejects any claim whose page the agent did not read in that run, or whose value that
page does not print, and sends the agent back to look again. Each accepted value comes with a
crop of its table rows, found through the PDF's word boxes rather than a model.

It comes with DatasheetQA, questions over 11 datasheets with held-out splits, and an evaluation
against plain text RAG and the datasheet-rag pipeline. On 40 held-out forum questions its page
recall@5 is 0.70 against datasheet-rag's 0.55 (difference 95% CI 0.00 to 0.30). Everything runs on free tiers
and a laptop CPU.

https://github.com/SanyamWadhwa07/pinout
