# DatasheetQA

Questions about 11 electronics datasheets, each answered by a value printed on a known page.
The datasheets themselves are not here: `src/pinout/datasheets.toml` gives each one's vendor
URL and SHA-256, and `pinout index` downloads and checks them.

## Splits

| Split | Questions | Written from | Used for |
|---|---|---|---|
| `dev.jsonl` | 42 answerable | the PDFs, by the author | tuning; a fixed 12-question subset for before-and-after runs |
| `dev-casual.jsonl` | the same 42, reworded | dev, worded the way people ask on a forum | tuning retrieval |
| `test.jsonl` | 41 answerable, 22 unanswerable | real forum threads, one per question | held-out scoring only |
| `test2.jsonl` | 40 answerable | other forum threads, one per question | scoring the retriever changed after `test` was scored |

**Test.** Each question paraphrases one thread on forum.arduino.cc (52) or the EEVblog forum
(11), linked in `source`. Electronics Stack Exchange, esp32.com and Reddit refused automated
access, so the split leans on Arduino users' questions. The author narrowed each thread's
question to one value (two for the 6 two-datasheet questions) and set the gold value and every
page that prints it. Answerable questions: 36 table, 4 text, 1 diagram, across all 11
datasheets. No gold fact or question is shared with dev, which a test checks.

Unanswerable questions have no `answers` and give a reason: `not_in_corpus` (9: the part, such
as a DRV8825 or a BME680, is not one of the 11), `not_printed` (6: the datasheet never states
it) or `typical_only` (7: only a typical value is printed, where the asker needs a guaranteed
limit; that typical value is in `evidence`, and citing it as a limit is wrong).

**Frozen.** `test.sha256` was committed with the split, before any system was tuned or scored
on it, and a test fails if the file changes. 30 test questions, picked with a fixed seed, are in
`docs/relabel.md`.

**Test2.** Pinout's page search lost to baseline D on `test`, so it was changed, tuned on `dev`
and `dev-casual` only. `test` had prompted that change, so it could no longer judge it. A
separate language-model run wrote `test2` from 40 threads not used in `test` (33 Arduino, 7
EEVblog), without seeing the search code or any result: 26 table, 12 text and 2 diagram
questions, 6 of them about two datasheets. It worked from summaries of the threads, and where a
thread asked for no single value it chose one that fits the situation. Nobody has checked its
labels independently. The new search was committed before `test2` was, and `test2.sha256`
before anything was scored on it.

**Second labelling.** Those 30 were labelled again by a separate language-model run that was
given only `docs/relabel.md` and the datasheets, and was told not to open this folder or any
system's output. Its labels are in `docs/relabel-answers.jsonl`. It agrees with the gold on
whether each question is answerable (30 of 30), on the value for every answerable question
(21 of 21, one printed as -0.3 V where the gold keeps the magnitude) and on a page that prints
it (21 of 21), and on the reason for 8 of the 9 unanswerable ones: for u19, about an
ESP32-WROOM-32 module, it chose `not_in_corpus` where the gold says `not_printed`. A model
checking a model's labels is weaker evidence than a second person would be, since the two can
share blind spots.

## Checks

A test asserts that every gold value, and every typical value in `evidence`, is printed on each
page listed for it. pypdfium2 cannot decode the IRLZ44N's text layer, so its values were checked
by eye on the page images. Each unanswerable reason was checked by searching that datasheet's
text, and by reading the table column on the page image for `typical_only`.

## Format

One JSON object per line: `id`, `type` (`text`, `table` or `diagram`), `question`, `answers`
(each `value`, `unit`, `doc`, `pages`; a unitless value such as a pin number or a fraction of
VDD has unit `""`), and for test `source`, plus `unanswerable` and `evidence` where they apply.

## Licence

The questions and gold answers are licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The linked threads belong to their
authors and the datasheets to their vendors; neither is copied here.
