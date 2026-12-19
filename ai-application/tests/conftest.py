"""Settings for every test, applied before the app reads .env (environment variables win over .env).

Tests never talk to outside services, even when .env has real values:
  - no Langfuse traces (Step 12): empty keys = tracing off
  - no Team 4 classifier call (Step 12): empty URL = no auto tags
"""

import os

os.environ["LANGFUSE_PUBLIC_KEY"] = ""
os.environ["LANGFUSE_SECRET_KEY"] = ""
os.environ["CLASSIFIER_URL"] = ""
