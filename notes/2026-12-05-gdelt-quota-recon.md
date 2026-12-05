# 2026-12-05 — GDELT quota and endpoint recon

Scope: test what GDELT actually permits from this VM before Phase 1 builds a poller on it.
Two DOC API requests total; no retry loop, no load.

## Task log

- [x] GDELT DOC 2.0 reachability and rate-limit behaviour from the VM
- [x] GDELT 15-minute raw file index (`lastupdate.txt`) reachability
- [ ] Sustained poll cadence validated (belongs to Phase 1 once the poller exists)
- [ ] 429 backoff exercised in code (Phase 1)

## DOC 2.0 API is rate-limited per source IP

**What it is** — `https://api.gdeltproject.org/api/v2/doc/doc` with
`mode=artlist&format=json&maxrecords=5&timespan=1h`.

**Why we did it** — The plan's exit gate requires GDELT quota/limits to be documented, and
the poller design (rolling window every 5 minutes) only works if the API answers at that
cadence from this host.

**What we implemented** — Two requests, 12 seconds apart:

    $ curl -sS -m 30 -o /tmp/gdelt-doc.json -w 'http=%{http_code} time=%{time_total}s size=%{size_download}\n' \
        'https://api.gdeltproject.org/api/v2/doc/doc?query=climate&mode=artlist&format=json&maxrecords=5&timespan=1h'
    http=429 time=10.831009s size=444
    Please limit requests to one every 5 seconds or contact kalev.leetaru5@gmail.com
    for larger queries. All high-traffic users should switch to our ngrams dataset: ...

    (after sleep 12)
    http=429 time=11.870038s size=444

There is no `Retry-After` or `X-RateLimit-*` header in the response, and the body is plain
text, not JSON. The API returned 429 on the first request of the session, so the limit is
applied per source IP, not per session or key. This VM sits behind shared NAT (iximiuz
Labs), so other tenants' traffic has already consumed the window. The message confirms the
documented operating cadence of one request every 5 seconds.

Consequences for Phase 1:

- The poller must treat 429 as the normal case, not an exception: exponential backoff with
  jitter, capped, and a persisted cursor so a throttled window is retried later.
- The rolling-window design already makes a missed poll self-healing; it must not advance
  the cursor when the request fails.
- DOC API availability is not guaranteed from this host. The demo must not depend on it
  being warm; the raw file path below is the fallback and the primary bronze backbone.

## Raw 15-minute files are reachable and fast

**What it is** — `https://data.gdeltproject.org/gdeltv2/lastupdate.txt`, the index of the
current GKG, events and mentions archives.

**Why we did it** — Raw files are content-addressed by timestamp, so ingestion is idempotent
by filename and needs no API quota. If this endpoint is healthy, bronze can be fed without
touching the throttled API.

**What we implemented** — One request:

    $ curl -sS -m 30 -o /tmp/gdelt-lastupdate.txt -w 'http=%{http_code} time=%{time_total}s size=%{size_download}\n' \
        https://data.gdeltproject.org/gdeltv2/lastupdate.txt
    http=200 time=0.160941s size=319
    49845 50819ac8fff663ac7e505fe16b97431b http://data.gdeltproject.org/gdeltv2/20261205184500.export.CSV.zip
    68913 a81854573546f6a81ef4908cfd1b37b6 http://data.gdeltproject.org/gdeltv2/20261205184500.mentions.CSV.zip
    2551942 375ae34c992dc716b5c4d9ecec44da12 http://data.gdeltproject.org/gdeltv2/20261205184500.gkg.csv.zip

The index is 319 bytes, returns in 0.16 s, and lists the current 15-minute batch with sizes
and MD5 checksums. The GKG file for a single window is ~2.5 MB compressed, so a 5-minute or
15-minute pull is negligible against the 79 GB disk.

## Verified vs inference

Verified: both DOC API attempts returned HTTP 429 in ~11 s with the "one every 5 seconds"
message and a plain-text body, including the first request of the session; `lastupdate.txt`
returned 200 in 0.16 s with three current archive URLs, sizes and MD5s.

Inference: the 429 is caused by the shared NAT egress IP rather than by this VM's own usage,
because the first request of the session was rejected. The 5-second cadence is quoted by
GDELT itself; whether a single request after a longer idle period succeeds from this host is
untested.
