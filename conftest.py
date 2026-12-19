"""The legacy FastAPI module reads these at import. Keep pytest local and inert."""
import os

os.environ.update(OLLAMA_MODEL="qwen3.5:9b", OLLAMA_BASE_URL="http://127.0.0.1:1",
                  NHOST_GRAPHQL_URL="http://127.0.0.1:1", NHOST_ADMIN_SECRET="offline-placeholder")
