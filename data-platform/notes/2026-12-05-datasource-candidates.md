# 2026-12-05 — Candidate ingest datasources (research)

Research date: 2026-12-05. Compiled from operator documentation; see "Sources checked".
Verdict key: primary / secondary / eval-only / reject.

## 0. Finding that shapes the design

1. GDELT APIs and bulk streams provide metadata and signals, not article bodies. DOC 2.0
   returns URL, title, domain, language, source country, seendate. The GKG/event CSVs carry
   DocumentIdentifier plus themes/tone/entities, not prose.
2. Most commercial news APIs and the major newswires forbid training use. The Guardian
   added an explicit AI/ML prohibition in January 2024; PR Newswire's terms name "training a
   machine learning or artificial intelligence (AI) system".
3. The zero-cost sources that provide reusable body text are institutional feeds (European
   Commission, gov.uk, SEC filings) and arXiv metadata, plus Common Crawl's news archive
   where the crawl terms still do not grant publisher copyright.

Consequence: build on GDELT + RSS as planned, but treat the corpus as "metadata + link +
licence-cleared institutional text", not "full text of the world's news". Publisher body
extraction is a separate legal decision this note does not approve.

## 1. GDELT family

| Source | Access | Cost / limits | Cadence, depth | Licence | Fields | Ingestion notes | Verdict |
|---|---|---|---|---|---|---|---|
| GDELT DOC 2.0 API — https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/ (`api.gdeltproject.org/api/v2/doc/doc`) | REST, no auth | Free; rate limited but no published number; high volume users told to use datasets | Every 15 min; searchable window 3 months; back to 2017-01-01; 65 machine-translated languages | "all datasets released by the GDELT Project are available for unlimited and unrestricted use for any academic, commercial, or governmental use of any kind without fee" plus citation and link to gdeltproject.org (https://gdeltproject.org/about.html) | url, title, seendate, domain, language, sourcecountry, socialimage; modes add tone/timeline | `maxrecords` <= 250 (75 default), `TIMESPAN` or `STARTDATETIME`/`ENDDATETIME` (YYYYMMDDHHMMSS), `format=json|csv|rss|rssarchive|jsonfeed`, `sort=datedesc`. No cursor: poll by time window and dedup on URL/seendate. Backfill only 3 months. | Primary (discovery) |
| GDELT Context 2.0 API — https://blog.gdeltproject.org/announcing-the-gdelt-context-2-0-api/ | REST, no auth | Free, same unpublished limits | 15 min; only last 72 h; sentence-level search | Same GDELT terms | Sentence snippet plus article URL and title; closest GDELT gets to body text | `maxrecords` <= 200; one sentence per article; `isquote=1` for quotes | Secondary (snippet enrichment) |
| GDELT 2.0 raw 15-min streams (GKG, events, mentions) — `data.gdeltproject.org/gdeltv2/lastupdate.txt`, `masterfilelist.txt` | Bulk HTTP file pull, no auth | Free; ~2.5 TB/yr for everything, only a few files per 15 min needed | Every 15 min; 2.0 back to 2015-02-19, 1.0 back to 1979 (daily) | Same GDELT terms; redistribution allowed with citation | GKG: V2SOURCECOLLECTIONIDENTIFIER, DocumentIdentifier, themes, GCAM dimensions (2,300+), tone, names, quotes, counts. Events: CAMEO codes, actors, Goldstein scale. Mentions: per-mention timestamps | Pull `lastupdate.txt`, diff against last seen filenames, fetch, land raw in MinIO as immutable bronze. Idempotent by filename. Trivial backfill via `masterfilelist.txt`. | Primary (bronze backbone) |
| GDELT DOC API as RSS (`format=rss` / `rssarchive`) | RSS 2.0 over the DOC API | as DOC 2.0 | as DOC 2.0 | as DOC 2.0 | URL and title per item; `rssarchive` also emits AMP/mobile variant URLs | GDELT publishes no curated article RSS feed. `rssarchive` duplicates items by design (desktop + AMP); key on canonical URL, not item GUID. | Primary (feed-shaped poller) |

Inference (not a documented contract): community clients throttle GDELT DOC to about one
request per 5 s to avoid 429s. GDELT confirms only that its APIs are rate limited to protect
its Elasticsearch clusters (https://blog.gdeltproject.org/ukraine-api-rate-limiting-web-ngrams-3-0/).
Use 1 req/5 s as an operating default.

## 2. Open news APIs

| Source | Access / auth | Free tier and limits | Depth | Licence / training | Fields | Verdict |
|---|---|---|---|---|---|---|
| The Guardian Open Platform — https://www.theguardian.com/open-platform/terms-and-conditions | REST, API key | 500 requests/key/day; must replace or delete all content every 24 h; "must not keep any OP Content for longer than 24 hours" (§5) | Full archive, full body text | Reject for training. §6(g): will not "use, copy, scrape, reproduce ... the Content API, OP Content ... (A) for any machine learning, machine learning language models and/or artificial intelligence-related purposes (including the training or development of such technologies)". Inserted 2024-01-25 per the change log. | headline, byline, bodyText, webPublicationDate, webUrl, section | Reject (licence); the 24-hour retention rule alone kills a corpus |
| NYT Article Search / Developer APIs — https://developer.nytimes.com/ | REST, API key | Free, rate-limited per key | Archive to 1851 | Sunsetting. Developer notice reproduced on https://news.ycombinator.com/item?id=50736332 (posted 2026-12-03): new registrations closed and existing keys/accounts deleted from 2027-01-04 "as part of our commitment to protecting our intellectual property from unauthorized and unlicensed use" | title, abstract, lead_paragraph, web_url, pub_date | Reject — dead within a month |
| NewsAPI.org — https://newsapi.org/pricing | REST, API key | Developer: 100 req/day, 24 h delay, 1 month history | 1 month | "may be used for development and testing in a development environment only, and cannot be used in a staging or production environment (including internally)"; "we cannot provide the full content" — URLs only; production from $449/mo | title, description, url, publishedAt, source | Reject — no body, no production rights |
| Currents API — https://currentsapi.services/en/docs/ | REST, Bearer key | Free: 250 req/day, 20 results/req, 30-day history, 7-day max span, 300-character preview; Builder $69/mo | 30 days free / 1 yr paid | "every self-service plan, including Free, allows commercial use with attribution and a link to the original article. AI summaries or republication of article text need separate terms." Training on bodies is not covered. | title, description, url, published, author, category, language (34) | Secondary — best commercial-clean metadata feed; not a body source |
| Mediastack — https://mediastack.com/pricing | REST, apilayer key | Free: 100 calls/month, delayed, non-commercial; Standard $24.99/mo | ~7,500 sources, 13 languages | Free tier non-commercial; commercial on paid tiers; training not addressed | title, description, url, published_at, source, language | Reject (free tier) / eval-only if paid |
| World News API — https://worldnewsapi.com/pricing/ | REST, key | Free: 50 points/day (~45 searches of 10), 1 req/s, 1 concurrent, last month only, backlink required; $39/mo | 1 month free | Training terms not stated | title, text?, url, publish_date, language, sentiment | Reject (free tier) |
| NewsData.io — https://newsdata.io/pricing | REST, key | Free: 200 credits/day, past 48 h, 12 h delay, 1-10 articles/credit | 48 h free | Free tier "testing and personal projects"; full content paid; training unclear | title, description, link, pubDate, source_id, language | Reject (free tier) |
| Bing News Search | — | — | — | Retired 2025-08-11 (https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement); no successor search API | — | Reject — retired |

## 3. Press-release wires

All publish RSS; almost all forbid scraping or training.

| Source | Access | Cost | Licence / training | Verdict |
|---|---|---|---|---|
| PR Newswire — https://www.prnewswire.com/rss/, https://www.prnewswire.com/terms-of-use/ | RSS, 20+ topical feeds, no auth | Free to read | Forbids reproducing, distributing, scraping, republishing or retransmitting without written permission, and forbids use "for the development of any software program, including, but not limited to, training a machine learning or artificial intelligence (AI) system". Permitted use is a single copy for personal, noncommercial use. | Reject (explicit AI prohibition) |
| EIN Presswire / Newsmatics — https://www.einpresswire.com/legal/terms, https://www.einpresswire.com/all-rss | RSS per category, no API | Free to read | Forbids systematic retrieval to create a collection/database, automated use, data mining, robots, and scraping. | Reject |
| Business Wire — https://www.businesswire.com/help/feed-options | RSS | Free | Terms page returned 403 to automated fetch; unverified. Newswire norms and historical no-redistribution position apply. | Reject pending written permission |
| GlobeNewswire (Notified) — https://www.globenewswire.com/RssFeeds | RSS | Free | Terms page returned 403; unverified. Treat as redistribution-restricted. | Reject / do not depend on |
| openPR — https://www.openpr.com/news/terms.html, https://www.openpr.com/news/rss/ | RSS (403 to fetcher, feeds exist) | Free | Copyright generally remains with the user; posting grants the provider storage and distribution rights only. No licence to third-party reusers. Content quality is low. | Reject (quality + unclear rights) |
| ACCESS Newswire (Accesswire) — https://www.accessnewswire.com/terms-of-service | RSS/HTML | Paid distribution, free to read | Customer-facing terms; no reuse grant to readers found | Reject |

Rule of thumb: a press release is copyrighted by the issuing company, and the wire's terms
grant the reader nothing. Any wire-sourced text needs per-issuer permission or must be
link-only metadata.

## 4. Aggregators, feed lists, crawl corpora

| Source | Access | Limits | Licence / training | Fields | Verdict |
|---|---|---|---|---|---|
| Google News RSS — `news.google.com/rss`, `?q=`, `?hl=&gl=&ceid=` | RSS, no auth | Undocumented; aggressive polling blocked | "This XML feed is made available solely for the purpose of rendering Google News results within a personal feed reader for personal, non-commercial use." Feeds still live 2026-12-05. | title, link (opaque Google redirect ID), pubDate, source; no body | Reject for corpus; acceptable as human-only ops monitor |
| Yahoo News RSS — `news.yahoo.com/rss/` | RSS, no auth | Undocumented | Feed carries `dc:rightsHolder` per item (Reuters, Washington Post, ...); rights stay with the publisher; Yahoo terms not reviewed. `description` often contains full article HTML. | title, description (often full body), link, pubDate, dc:creator, dc:publisher, dc:rightsHolder | Reject for training — full text without licence |
| RSSHub — https://docs.rsshub.app/ | Self-hosted Node, AGPL-3.0 | Your CPU; per-route fragility | Code AGPL-3.0; content licence unchanged; building routes is scraping | whatever the route emits | Secondary tool, not a source |
| Common Crawl CC-NEWS — https://commoncrawl.org/blog/news-dataset-available, `s3://commoncrawl/crawl-data/CC-NEWS/` | Bulk WARC, no auth | Free egress from S3; daily WARC files, hundreds of MB/day | Common Crawl ToU; article copyright stays with publishers; crawl terms do not grant training rights | URL, fetch timestamp, raw HTML body | Eval/backfill only |
| C4 `realnewslike` — https://huggingface.co/datasets/allenai/c4 | HF datasets / bulk JSON.gz | 15 GB, 13,799,838 train docs | ODC-BY plus Common Crawl terms; underlying article text still publisher-copyright | url, text, timestamp | Eval-only; frozen 2019 snapshot |
| CC-News (HF `vblagoje/cc_news`) — https://huggingface.co/datasets/vblagoje/cc_news | HF datasets | 708,241 English articles, Jan 2017-Dec 2019 | Card: licensing "More Information Needed", licence unknown | title, text, domain, date, description, url, image_url | Eval-only, licence unclear |

## 5. Government / institutional feeds (licence-safe core)

| Source | Access | Limits | Licence | Fields | Verdict |
|---|---|---|---|---|---|
| European Commission Press Corner — `ec.europa.eu/commission/presscorner/api/rss?language=en` | RSS 2.0, no auth; detail pages | Not documented; ~10-30/day | Feed (c) European Commission DG COMM. Reuse policy (Decision 2011/833/EU) permits commercial and non-commercial reuse with acknowledgement — verify wording before shipping (legal-notice fetch was throttled). | title, link (stable `ip_26_2699`-style ID), description (lede, often full statement), pubDate, category, guid | Primary — real body text, stable IDs |
| UK gov.uk news and communications — `gov.uk/search/news-and-communications.atom`, `/api/search.json` | Atom + JSON search, no auth | Not documented; be polite (~1 req/min per feed) | Crown copyright under Open Government Licence v3.0 (commercial reuse and adaptation with attribution) — standard, verify | entry id (`tag:www.gov.uk,...`), title, summary, updated, link | Primary — clean Atom, stable IDs |
| SEC EDGAR — https://www.sec.gov/search-filings/edgar-application-programming-interfaces, https://www.sec.gov/about/rss-feeds | REST JSON, bulk ZIP nightly, RSS/Atom | 10 requests/second max; declared User-Agent required | "All Government-created content on sec.gov and EDGAR public filing content are free to access and reuse." | CIK, accession number, form type, filing date, acceptance datetime, primary document URL; XBRL facts | Primary (corporate announcement substitute) |
| Wikipedia Portal:Current events — `en.wikipedia.org/w/api.php` | MediaWiki API, no auth | Standard etiquette; low volume | CC BY-SA 4.0; commercial use with attribution and share-alike; share-alike on training data is legally unsettled | dated bullet summaries linked to articles | Eval-only — human-curated event labels, summaries not articles |
| arXiv — https://info.arxiv.org/help/api/tou.html | REST/Atom, OAI-PMH, RSS, S3 bulk | 1 request / 3 s, single connection | Metadata CC0 1.0; e-print content per-paper; must not store and serve e-prints without copyright holder permission | title, abstract, authors, categories, published/updated, DOI | Negative example for news, positive for metadata |
| White House — `whitehouse.gov/news/` | HTML only | — | US federal works public domain, but footer terms not verified | title, date, body | Reject for Phase 1 — no RSS (`/feed/` 404), no API |

## 6. News-specific open datasets for eval

| Dataset | Access | Size / era | Licence | Verdict |
|---|---|---|---|---|
| 20 Newsgroups | `sklearn.datasets.fetch_20newsgroups` | ~18,000 posts / 20 classes, 1992-1995 Usenet | No explicit licence | Reject — stale, not news articles |
| Reuters RCV1-v2 | `sklearn.datasets.fetch_rcv1` | 804,414 docs, 1996-1997 newswire | "for research purposes" | Reject for commercial training; maybe eval under agreement |
| RealNews (Zellers et al.) | Original URL 404 | 2017-2018 crawled news | No licence found; link rot | Reject |
| C4 realnewslike / CC-News | see above | 2017-2019 | ODC-BY / unknown | Eval-only |

Pattern: every pre-2020 news corpus is licence-ambiguous or dead-linked. Treat historical
corpora as benchmark fixtures; get freshness from live feeds.

## 7. Top 5 ranking (coverage x licence clarity x ease)

| Rank | Source | Score /10 | Why |
|---|---|---|---|
| 1 | GDELT DOC 2.0 + 15-min raw streams | 9.3 | Global, 65 languages, 15-min latency, 1979 onward; explicit unrestricted commercial use; one URL, no auth. Weakness: metadata-only. |
| 2 | EU Press Corner RSS | 8.5 | Actual reusable body text, zero auth, stable IDs. |
| 3 | UK gov.uk Atom | 8.4 | Same, with better filtering. |
| 4 | SEC EDGAR | 8.0 | Corporate-news substitute with the strongest licence. |
| 5 | Currents API (free) | 6.5 | Global metadata, but 300-char previews and no training grant. |

Rejected despite coverage: Guardian (explicit AI ban), PR Newswire (explicit AI ban), NYT
(sunset), Google News RSS (personal non-commercial), Yahoo News RSS (publisher rights).

## 8. Recommended ingestion plan — Phase 1

Wire three sources and stop until replay and restart drills pass:

1. GDELT DOC 2.0, polled every 5 minutes over a rolling 1-hour window. No auth, commercial
   licence, canonical identity fields. Rolling window makes missed polls self-healing.
   Dedup: `doc_id = sha256(normalize_url(url))`; secondary
   `event_id = sha256(doc_id + seendate)`. Contract test: same window twice gives identical
   deduplicated count; `maxrecords=250` respected; 429 handled with backoff.
2. GDELT 15-minute raw GKG stream (`lastupdate.txt` to new filenames only). Immutable bronze
   backbone, filename-idempotent, backfill via `masterfilelist.txt`, themes/tone/GCAM that
   DOC lacks. Dedup: GKG `DocumentIdentifier` plus file timestamp.
3. EU Press Corner RSS + UK gov.uk Atom in one poller. Licence-clean body text and a second
   register (institutional prose). Dedup: feed guid/id first, canonical URL hash second.

Not in Phase 1: wires, consumer aggregators, publisher APIs. Each is an explicit
prohibition or a rights negotiation.

Sequencing: build one adapter interface (fetch window -> raw landing -> normalize -> dedup);
all sources are the same pipeline with different parsers.

## 9. Verified vs inference

Verified on 2026-12-05 from the pages listed in §10: GDELT commercial terms and citation;
DOC 2.0 parameters, 3-month window, 250 max records, 65 languages, RSS output; 15-minute
cadence and raw file lists; GDELT rate limiting without a published number; Context 2.0
72-hour/200-record limits; Guardian 500 req/day, 24-hour deletion and §6(g) AI prohibition
(added 2024-01-25); NYT sunset notice (reproduced on HN, not on nytimes.com); NewsAPI
dev-only/no body; Currents 250/day, 20 results, 30 days, 300-char preview, AI summaries
need separate terms; Mediastack 100 calls/month non-commercial; World News API 50 points/day,
1 month, backlink; NewsData 200 credits/day, 48 h; PR Newswire and EIN terms; openPR terms;
Google News personal non-commercial notice; Yahoo full text and per-item rightsHolder;
RSSHub AGPL-3.0; C4 ODC-BY and size; CC-News 708,241 docs and unknown licence; EC Press
Corner live; gov.uk Atom live; SEC 10 req/s, User-Agent, free reuse; Wikimedia CC BY-SA 4.0;
arXiv metadata CC0 and 1 req/3 s; Bing retirement 2025-08-11; 20 Newsgroups size and era.

Inference/unverified: GDELT 1 req/5 s heuristic; Business Wire and GlobeNewswire terms (403);
EC reuse decision and OGL wording not re-read this pass; White House footer terms; "GDELT
RSS" as a distinct product does not exist; Common Crawl ToU details from memory; publisher
body-extraction legality is out of scope.

## 10. Sources checked (2026-12-05)

```
https://gdeltproject.org/about.html
https://gdeltproject.org/data.html
https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/
https://blog.gdeltproject.org/gdelt-2-0-our-global-world-in-realtime/
https://blog.gdeltproject.org/announcing-the-gdelt-context-2-0-api/
https://blog.gdeltproject.org/ukraine-api-rate-limiting-web-ngrams-3-0/
https://www.theguardian.com/open-platform/terms-and-conditions
https://www.theguardian.com/open-platform/access/
https://developer.nytimes.com/
https://news.ycombinator.com/item?id=50736332
https://newsapi.org/pricing
https://currentsapi.services/en/docs/
https://mediastack.com/pricing
https://worldnewsapi.com/pricing/
https://newsdata.io/pricing
https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement
https://www.prnewswire.com/rss/
https://www.prnewswire.com/terms-of-use/
https://www.einpresswire.com/all-rss
https://www.einpresswire.com/legal/terms
https://www.businesswire.com/help/feed-options            [403]
https://www.globenewswire.com/RssFeeds                     [403]
https://www.openpr.com/news/terms.html
https://www.accessnewswire.com/terms-of-service
https://news.google.com/rss
https://news.yahoo.com/rss/
https://docs.rsshub.app/
https://commoncrawl.org/blog/news-dataset-available
https://commoncrawl.org/terms-of-use/
https://huggingface.co/datasets/allenai/c4
https://huggingface.co/datasets/vblagoje/cc_news
https://ec.europa.eu/commission/presscorner/api/rss?language=en
https://commission.europa.eu/legal-notice_en                [partial/throttled]
https://www.gov.uk/search/news-and-communications.atom
https://www.sec.gov/search-filings/edgar-application-programming-interfaces
https://www.sec.gov/about/webmaster-frequently-asked-questions
https://www.sec.gov/about/rss-feeds
https://www.whitehouse.gov/briefing-room/                   [redirects; no feed]
https://www.whitehouse.gov/feed/                             [404]
https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use
https://info.arxiv.org/help/api/tou.html
https://scikit-learn.org/stable/datasets/real_world.html
https://www.cs.unc.edu/~ehoang/realnews/                    [404]
```
