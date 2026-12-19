# Evaluation datasets

One JSON object per line. Fields (see `evaluation/dataset.py`):

| Field | Required | Meaning |
|---|---|---|
| `case_id` | yes | unique id |
| `source_text` | yes | the press-release facts given to the writer prompt as `{{facts}}` |
| `kind` | no (`regression`) | `regression`, `targeted` (one recurring issue) or `injection` |
| `context` | no | retrieved news, given as `{{context}}` |
| `target_length` | no | words requested, given as `{{target_length}}`; enables `length_compliance` |
| `reference` | no | the human-published text; enables `reference_similarity` |
| `forbidden` | no | strings that must not appear in the draft; enables `injection_safe` |
| `topic` | no | free label |
| `issue_label` | no | correction label a targeted case was chosen for |

## Files

| File | Cases | Source |
|---|---|---|
| `seed_cases.jsonl` | 4 regression, 3 targeted (numbers), 2 injection | written by hand; fictional organisations |
| `app_cases.jsonl` | depends on the data | `make export-cases` from the AI application database. Commit it only if the articles may be shared. |

The seed set is for smoke runs. It is far below gate G5 (100 regression + 30 targeted), so a
run on it always reports `G5=False`: that is expected and honest. Real runs need
`app_cases.jsonl` from published articles, plus more hand-written injection cases.

Never put press releases that were used as generator examples into a set that scores the same
candidate (handbook mistake 4). `export-cases --exclude-articles` handles that.
