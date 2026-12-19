# Data Platform contract (copy)

Copied from `data-platform/schemas/avro/` (Data Platform owns these files).
AI Application's schemas in `../` must stay BACKWARD compatible with them:
same record names and fields, AI Application additions only as optional fields with a default.
In dev, `scripts/create_topics.py --team1-baseline` registers these first, so the Schema
Registry itself checks that AI Application's versions are compatible.
