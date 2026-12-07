DatasheetQA test: 41 answerable questions; counts in brackets.

Page recall@5, with a 95% bootstrap interval over questions for All:

| Retriever | Text (4) | Table (36) | Diagram (1) | Two-doc (6) | No text layer (3) | All (41) | All, 95% CI |
|---|---|---|---|---|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | 1.00 | 0.79 | 1.00 | 0.58 | 0.83 | 0.82 | [0.71, 0.91] |
| Pinout 0.1.1 hybrid (colSmol + BM25) | 1.00 | 0.54 | 1.00 | 0.25 | 0.67 | 0.60 | [0.45, 0.73] |
| A: bge-small text chunks | 1.00 | 0.57 | 1.00 | 0.42 | 0.17 | 0.62 | [0.48, 0.77] |
| BM25 alone | 1.00 | 0.78 | 1.00 | 0.50 | 0.17 | 0.80 | [0.68, 0.90] |
| colSmol alone | 1.00 | 0.38 | 1.00 | 0.08 | 0.67 | 0.45 | [0.30, 0.60] |
| B, C: Pinout hybrid | 1.00 | 0.74 | 1.00 | 0.58 | 0.17 | 0.77 | [0.65, 0.88] |

B, C: Pinout hybrid minus each other retriever, paired over the same questions:

| Retriever | Difference in recall@5 | 95% CI |
|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | -0.05 | [-0.15, +0.05] |
| Pinout 0.1.1 hybrid (colSmol + BM25) | +0.17 | [+0.00, +0.34] |
| A: bge-small text chunks | +0.15 | [+0.05, +0.26] |
| BM25 alone | -0.04 | [-0.15, +0.06] |
| colSmol alone | +0.32 | [+0.15, +0.49] |
