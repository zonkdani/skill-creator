# Literature Discovery and Citation Verification Guide

## Discovery
`scripts/literature.py search --query "..."` queries the arXiv API when
network is available. Offline it returns `unavailable-offline`.

## Citation verification
- `validate-arxiv --id NNNN.NNNNN` checks identifier format.
- `validate-doi --doi 10.xxxx/...` checks DOI format.
- `verify --arxiv NNNN.NNNNN` cross-checks against the arXiv API and returns
  `verified` (with title/authors) only when the lookup actually succeeded;
  offline it returns `unverified-offline`.
- `parse-bibtex --file refs.bib` extracts entries for corpus building.
- `verify_results.py citations --text-file report.md --verified '[...]'`
  flags every arXiv-style ID mentioned in a report that is not in the verified
  corpus — this is the hallucination detector for citations.

## Rules
- A citation is "verified" only if the metadata lookup ran and matched.
- Format-valid but unverified IDs must be labelled as such in reports.
- Never invent titles, authors, venues, or years.
