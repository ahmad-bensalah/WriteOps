"""Step 10 live check (T2-AC1): submit a press release, watch the SSE stream, time everything.

    make stream-check        (needs: make api, make relay, make worker running)

Prints when each node starts, when the first word of the draft arrives, and when it is done.
T2-AC1 = the API answers 202 and the draft streams token by token within 5 s.
Uses the REAL free LLMs once (one article).
"""

import json
import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
API = "http://localhost:8000"
PASSWORD = dotenv_values(ROOT / ".env").get("DEMO_USER_PASSWORD")


def main() -> int:
    sample = json.loads((ROOT / "data/sample_press_release.json").read_text())
    body = {"title": sample["title"], "body": sample["source_text"],
            "language": sample["language"], "target_length_words": sample["target_length_words"]}
    with httpx.Client(base_url=API, timeout=30) as c:
        token = c.post("/api/v1/auth/token", data={"username": "sara@writeops.dev",
                                                   "password": PASSWORD}).json()["access_token"]
        c.headers["Authorization"] = f"Bearer {token}"

        t0 = time.monotonic()
        r = c.post("/api/v1/press-releases", json=body)
        t_202 = time.monotonic() - t0
        print(f"POST /press-releases -> {r.status_code} in {t_202 * 1000:.0f} ms")
        if r.status_code != 202:
            print(r.text)
            return 1
        stream_url = r.json()["stream_url"]
        print(f"stream: {stream_url}\n")

        first_event = first_token = None
        tokens = 0
        draft = ""
        with c.stream("GET", stream_url, timeout=httpx.Timeout(30, read=600)) as s:
            event = None
            for line in s.iter_lines():
                now = time.monotonic() - t0
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: ") and event:
                    data = json.loads(line[6:])
                    first_event = first_event if first_event is not None else now
                    if event == "token":
                        if first_token is None:
                            first_token = now
                            print(f"{now:6.2f} s  FIRST WORD: {data['t']!r}")
                        tokens += 1
                        draft += data["t"]
                    elif event == "node":
                        if data == {"node": "write", "status": "started"}:
                            draft = ""
                        print(f"{now:6.2f} s  node {data['node']:<12} {data['status']}")
                    else:
                        print(f"{now:6.2f} s  {event} {data}")
                    if event in ("done", "error"):
                        break

    print(f"\n202 answer      : {t_202 * 1000:.0f} ms")
    print(f"first SSE event : {first_event:.2f} s" if first_event is not None else "no event")
    print(f"first word      : {first_token:.2f} s" if first_token else "no word")
    print(f"tokens streamed : {tokens}, draft = {len(draft.split())} words")
    ok = r.status_code == 202 and first_token is not None and first_token < 5
    print(f"\nT2-AC1 (202 + first word < 5 s): {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
