DatasheetQA dev: 42 answerable questions; counts in brackets.

Answers correct, out of the questions each system has run:

| System | Text (13) | Table (21) | Diagram (8) | Two-doc (8) | No text layer (5) | All (42) | Unsupported claims | Calls per question |
|---|---|---|---|---|---|---|---|---|
| A | 3/4 | - | - | - | - | 3/4 | 2/8 | 1.0 |

Page recall@5, with a 95% bootstrap interval over questions for All:

| Retriever | Text (13) | Table (21) | Diagram (8) | Two-doc (8) | No text layer (5) | All (42) | All, 95% CI |
|---|---|---|---|---|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | 0.88 | 0.76 | 0.50 | 0.69 | 0.70 | 0.75 | [0.63, 0.86] |
| A: bge-small text chunks | 0.77 | 0.50 | 1.00 | 0.56 | 0.10 | 0.68 | [0.55, 0.81] |
| BM25 alone | 0.88 | 0.64 | 0.75 | 0.38 | 0.30 | 0.74 | [0.62, 0.86] |
| colSmol alone | 0.77 | 0.43 | 0.50 | 0.38 | 0.50 | 0.55 | [0.40, 0.69] |
| B, C: Pinout hybrid | 0.88 | 0.67 | 0.75 | 0.56 | 0.50 | 0.75 | [0.62, 0.87] |

B, C: Pinout hybrid minus each other retriever, paired over the same questions:

| Retriever | Difference in recall@5 | 95% CI |
|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | +0.00 | [-0.15, +0.15] |
| A: bge-small text chunks | +0.07 | [-0.10, +0.25] |
| BM25 alone | +0.01 | [-0.14, +0.15] |
| colSmol alone | +0.20 | [+0.08, +0.33] |
