# Step 5 — Outbox + Kafka events (handbook §8.3, §17)

> **In simple words**
> When something important happens (a press release arrives, an article is published, …), the other
> teams and our AI worker must be told. We post an **event** on **Kafka** (the shared message
> system). To never lose an event, we first write it in a database table (the **outbox**) together
> with the change itself. A small program (the **relay**) sends those rows to Kafka every half
> second, and retries until Kafka confirms. Events use **Data Platform's exact format**, plus a few
> optional fields for us.

**The story:** Karim clicks *Publish*. In one save, the database gets: article status = PUBLISHED **and**
one outbox row "article.published". Half a second later the relay picks up the row, sends it to Kafka,
and Kafka confirms. The relay marks the row as sent. Data Platform's pipeline reads it and stores it in their
archive. If Kafka had been down at that moment, the row would stay in the outbox and be sent as soon as Kafka came back.
If the event were broken, it would go to `article.published.dlq` and not block the others.

**Remember this (for the presentation):**
1. Outbox = the event is saved together with the change; the relay sends it later → **never lost**.
2. Same format as Data Platform (Avro + Schema Registry); we only add optional fields → their pipeline keeps working
   (the registry itself checked it: "compatible").
3. `event_id` is fixed per fact (e.g. one per published article) → duplicates are easy to remove (T2-AC3).

---

## Goal

Every business change (submit, review, publish, feedback, …) becomes an **event in Redpanda (Kafka)**,
in **Data Platform's format**, and is **never lost** even if Kafka is down.

**Done when:** events are visible in Redpanda Console, the Schema Registry accepts our schemas as
compatible with Data Platform's, and outbox rows are marked as sent.

## Key ideas

| Word | Meaning |
|---|---|
| **Event** | A message saying "this happened": `feedback.received`, `article.published`, … |
| **Topic** | A named channel in Kafka. Topic name = event type (Data Platform's rule). |
| **Avro** | A compact binary format with a **schema** (list of fields and types). |
| **Schema Registry** | Stores every schema version. Refuses a new version that would break old readers. |
| **BACKWARD compatible** | The new schema can read old events. We only **add optional fields** (`null` by default). |
| **Transactional outbox** | Write the event into a table in the same transaction as the change; a separate process sends it later. |
| **Relay** | That separate process: every 500 ms it sends unsent outbox rows to Kafka. |
| **DLQ (dead letter queue)** | A side topic (`<topic>.dlq`) for events that cannot be sent, so they do not block the others. |
| **At least once** | An event may arrive twice, never zero times. Duplicates are removed with the fixed `event_id`. |

## Why an outbox? (the problem)

Without it, the API would do: `save article` then `send to Kafka`.

| What goes wrong | Result |
|---|---|
| Kafka down after the save | article saved, **event lost** → the AI never writes the draft |
| API crashes between the two | same: event lost |
| Send first, then the save fails | event about an article that **does not exist** |

With the outbox, the article and its event are saved by **one commit** (Step 4). The relay sends it
afterwards and retries until Kafka confirms.

## The flow

```
API request
   └─ one transaction:  UPDATE articles ...  +  INSERT INTO outbox (published_at = NULL)
                                                         │
relay (every 500 ms) ────────────────────────────────────┘
   1. SELECT 100 rows WHERE published_at IS NULL  FOR UPDATE SKIP LOCKED
   2. Avro-serialize each envelope (schema from schemas/avro/)
   3. produce to topic = event_type, key = article_id
   4. flush: wait until Redpanda confirms (acks=all)
   5. confirmed → published_at = now
      broker error → attempts + 1, last_error        (retried next round)
      bad data or 10 failed attempts → <topic>.dlq   (published_at set, last_error = "sent to dlq")
   6. COMMIT
                     │
                     ▼
Redpanda topics ──► Data Platform (Flink → bronze lake), AI Application worker (Step 8), LLMOps (feedback)
```

**Key = article_id**: all events of one article go to the same partition, so they stay **in order**.

## Part A — Event schemas (`schemas/avro/`)

Data Platform already defined the format (an *envelope* + a *payload*). We **reuse it** and only add optional
fields, so Data Platform's pipeline keeps working.

Envelope (Data Platform, same for every event):
`event_id, event_type, event_time (ms), ingested_at (ms), source ("writeops-api"), schema_version`

| File | Status | What AI Application adds | Who uses it |
|---|---|---|---|
| `team1/*.avsc` | exact copy of Data Platform | — | reference + compatibility tests |
| `press_release_received.avsc` | Data Platform + optional fields | `article_id, execution_id, owner_id, target_length_words, section` | Data Platform lake; **our AI worker** (Step 8) |
| `article_reviewed.avsc` | Data Platform + optional | `execution_id, edit_ratio` | Data Platform, LLMOps |
| `feedback_received.avsc` | Data Platform + optional | `execution_id, rating, correction_tags, auto_tags, edited_text, prompt_version` | LLMOps (joins feedback with AI traces) |
| `article_generated.avsc` | new | word count, prompt versions, model, fact-check summary | LLMOps/MLOps Platform |
| `article_published.avsc` | new | who/when, version, word count | everyone; **once per article** (T2-AC3) |
| `agent_execution_completed.avsc` | new | status, tokens, cost, latency, error | LLMOps (cost), MLOps Platform (monitoring) |

**Example:** we send `press-release.received` with `article_id = "article-123"`. Data Platform's Flink only
knows its own fields: it ignores `article_id` and writes the event to the lake. Nothing breaks.

**`event_id` is fixed:** `sha256("article.published:" + article_id)`. Publishing the same article
always gives the same id → any consumer can drop a duplicate.

## Part B — Topics + schema registration (`scripts/create_topics.py`, `make topics`)

| Stage | What it does |
|---|---|
| 1. Topics | Data Platform's 5 topics (only if missing), our 3 new topics, and one `.dlq` per topic we produce → **14 topics** |
| 2. Data Platform baseline (`--team1-baseline`, dev only) | registers Data Platform's schemas first (version 1), as if Data Platform had run |
| 3. AI Application schemas | sets **BACKWARD**, asks the registry "compatible?", then registers (version 2 for shared events) |

Names follow Data Platform's code: topic `feedback.received`, subject `feedback.received-value`.

Result: `feedback.received-value` has **v1 (Data Platform)** and **v2 (AI Application)** on the same topic.
On the real Data Platform stack, run the script **without** `--team1-baseline`.

## Part C — The relay

| File | What it does |
|---|---|
| `api/app/kafka.py` | one producer (same settings as Data Platform: `enable.idempotence`, `acks=all`), one Avro serializer per topic, **no auto-register** (a wrong event can never create a new schema version) |
| `api/app/services/outbox_relay.py` | `relay_once` (one batch) and `run_forever` (loop every 500 ms) |
| `api/app/config.py` | `OUTBOX_RELAY_IN_API`, `outbox_interval_ms=500`, `outbox_batch_size=100`, `outbox_max_attempts=10` |
| `api/app/main.py` | if `OUTBOX_RELAY_IN_API=true`, the relay runs inside the API |
| `Makefile` | `make relay`: the relay as its own process (default, like production) |

### The 4 situations

| Situation | What happens |
|---|---|
| Normal | sent, confirmed, `published_at` filled |
| Kafka down | `attempts + 1`, `last_error` saved, row stays unsent → sent automatically when Kafka is back |
| Relay crashes after sending, before commit | row still unsent → sent again → duplicate, removed by `event_id` (at least once) |
| Event does not fit its schema | goes to `<topic>.dlq` with the error; the other events keep flowing |

### `FOR UPDATE SKIP LOCKED`

If 2 relays run, relay A **locks** the rows it is sending; relay B **skips** them and takes others.
No event is sent twice by two relays at the same time.

## Part D — Redpanda Console

`deploy/docker-compose.dev.yml` → service `redpanda-console`, **http://localhost:8090**
(8080 is MLOps Platform's classifier). Shows topics, messages (Avro decoded with the registry) and schemas.

## How to check it (Part E)

```bash
make topics                                   # 14 topics, 10 schema versions
make relay                                    # leave it running, in another terminal:
uv run pytest tests/integration/test_outbox_relay.py -v
```

| Check | Result we got |
|---|---|
| Run `make topics` twice | 2nd run: 14 topics "exist", same schema ids → safe to repeat |
| Breaking change (new required field without default) | registry answers `compatible? False` |
| Demo event sent | outbox row `published_at` set; message key = `article_id`; header `event_id` |
| Read it with **Data Platform's old schema** | works; Data Platform sees its 10 fields, ignores ours |
| Full story (4 events) | all 4 sent, all readable with Data Platform's schemas; `article.published` id = sha256 |
| Bad event | in `feedback.received.dlq` with `"error": "serialization: ..."` |
| Kafka down → back | `failed: 1, attempts = 1` → next round `sent: 1` |
| Two relays | B gets 0 rows while A holds them, then 1 |
| All tests | 46 passed, ruff clean |

In the Console (http://localhost:8090): **Topics → press-release.received → Messages**.
Or with rpk: `docker exec team2-dev-redpanda-1 rpk topic consume press-release.received -n 1`.

### Two bugs found by these checks (and fixed)

1. `create_topics.py` crashed on the 2nd run: the Kafka client refuses an empty "create" list → skip it.
2. When Kafka was down, the delivery callback crashed: a failed message comes back **without headers**,
   so `event_id` could not be read → each row now gets its own callback that already knows its `event_id`.

## Questions you may get

- **Why not send to Kafka directly from the API?** Two systems cannot be saved "together". The outbox
  turns it into one database commit + a retry loop.
- **Why Avro and not JSON?** Data Platform uses Avro + Schema Registry: types are checked and breaking changes
  are refused before they reach production.
- **Why can Data Platform read our events?** We only added optional fields. Avro readers skip fields they
  do not know, and fill missing optional fields with `null`.
- **Why `.dlq` per topic and not Data Platform's single `dlq`?** We know which event failed and can replay it
  to the right topic. Data Platform's `dlq` topic stays for Data Platform.
