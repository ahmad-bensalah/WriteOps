# Team 1 contract (copy)

Copied from `team1-data-pipeline/schemas/avro/` (Team 1 owns these files).
Team 2's schemas in `../` must stay BACKWARD compatible with them:
same record names and fields, Team 2 additions only as optional fields with a default.
In dev, `scripts/create_topics.py --team1-baseline` registers these first, so the Schema
Registry itself checks that Team 2's versions are compatible.
