"""The real app plus a route that fails with personal data in its error, for test_logging_privacy."""
import logging

from app.main import app


@app.get("/boom")
def boom():
    logging.getLogger("probe").error("Saving person@example.com with SEVIS N0012345678")
    raise RuntimeError("Failing row contains person@example.com, N0012345678, private-value-xyz")
