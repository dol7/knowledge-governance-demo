import os
import tempfile

import pytest
from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("KH_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("KH_RATE_LIMIT", "off")
os.environ.setdefault("KH_TRACE_DB_PATH", os.path.join(tempfile.mkdtemp(), "traces.db"))

live = pytest.mark.skipif(not (os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("GEMINI_API_KEY")),
                          reason="live model test: needs ANTHROPIC_API_KEY and GEMINI_API_KEY")
