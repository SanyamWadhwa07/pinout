DatasheetQA dev: 42 answerable questions; counts in brackets.

Text model: groq:openai/gpt-oss-20b.

Answers right: every gold value cited on an answerable question, an abstention on an
unanswerable one. Intervals are 95% bootstrap over questions; the difference from D is
paired over the questions both systems ran.

| System | Answerable (42) | Unanswerable (0) | All | 95% CI | Minus D | 95% CI | Typical cited as a limit (0) | Column named | Tokens per question |
|---|---|---|---|---|---|---|---|---|---|
| C | 4/8 | - | 0.50 | [0.12, 0.88] | - | - | - | 2/2 | 12,754 |

Answers correct, out of the questions each system has run:

| System | Text (13) | Table (21) | Diagram (8) | Two-doc (8) | No text layer (5) | All (42) | Unsupported claims | Calls per question | Tokens per question |
|---|---|---|---|---|---|---|---|---|---|
| C | 2/3 | 2/4 | 0/1 | - | 0/1 | 4/8 | 0/5 | 5.1 | 12,754 |

Page recall@5, with a 95% bootstrap interval over questions for All:

| Retriever | Text (13) | Table (21) | Diagram (8) | Two-doc (8) | No text layer (5) | All (42) | All, 95% CI |
|---|---|---|---|---|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | 0.88 | 0.76 | 0.50 | 0.69 | 0.70 | 0.75 | [0.63, 0.86] |
| Pinout 0.1.1 hybrid (colSmol + BM25) | 0.88 | 0.67 | 0.75 | 0.56 | 0.50 | 0.75 | [0.62, 0.87] |
| A: bge-small text chunks | 0.77 | 0.50 | 1.00 | 0.56 | 0.10 | 0.68 | [0.55, 0.81] |
| BM25 alone | 0.88 | 0.64 | 0.75 | 0.38 | 0.30 | 0.74 | [0.62, 0.86] |
| colSmol alone | 0.77 | 0.43 | 0.50 | 0.38 | 0.50 | 0.55 | [0.40, 0.69] |
| B, C: Pinout hybrid | 0.96 | 0.67 | 1.00 | 0.44 | 0.20 | 0.82 | [0.70, 0.92] |

B, C: Pinout hybrid minus each other retriever, paired over the same questions:

| Retriever | Difference in recall@5 | 95% CI |
|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | +0.07 | [-0.10, +0.24] |
| Pinout 0.1.1 hybrid (colSmol + BM25) | +0.07 | [-0.07, +0.23] |
| A: bge-small text chunks | +0.14 | [+0.02, +0.27] |
| BM25 alone | +0.08 | [-0.02, +0.20] |
| colSmol alone | +0.27 | [+0.10, +0.45] |
