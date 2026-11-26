DatasheetQA: 42 questions; question counts in brackets.

Page recall@5:

| Retriever | Text (13) | Table (21) | Diagram (8) | Two-doc (8) | No text layer (5) | All (42) |
|---|---|---|---|---|---|---|
| A: bge-small text chunks | 0.77 | 0.50 | 1.00 | 0.56 | 0.10 | 0.68 |
| BM25 alone | 0.81 | 0.55 | 0.75 | 0.38 | 0.10 | 0.67 |
| colSmol alone | 0.77 | 0.43 | 0.50 | 0.38 | 0.50 | 0.55 |
| B, C: hybrid (RRF) | 0.88 | 0.60 | 0.75 | 0.38 | 0.50 | 0.71 |
