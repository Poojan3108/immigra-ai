"""Builds search passages for new or changed source documents. Run: python -m scripts.build_search_index"""
import sys

from app.db import admin_connection
from app.search import embed_passages, split_passages

BATCH = 64
INSERT = (
    "insert into public.source_passages (document_id, position, heading, body, embedding) "
    "values (%s, %s, %s, %s, %s::extensions.vector)"
)


def main() -> int:
    with admin_connection() as connection:
        documents = connection.execute(
            "select id, citation, title, body, content_hash from public.source_documents "
            "where indexed_hash is distinct from content_hash order by citation"
        ).fetchall()
    print(f"{len(documents)} documents to index", flush=True)

    total = 0
    for done, (document_id, citation, title, body, content_hash) in enumerate(documents, start=1):
        passages = split_passages(body)
        # The citation and title give each piece context that its own words may not carry.
        vectors = []
        for start in range(0, len(passages), BATCH):
            batch = passages[start : start + BATCH]
            vectors.extend(embed_passages([f"{citation} {title}\n{passage}" for passage in batch]))
        heading = f"{citation} {title}"
        rows = [(document_id, position, heading, passages[position], vectors[position]) for position in range(len(passages))]
        with admin_connection() as connection, connection.cursor() as cursor:
            cursor.execute("delete from public.source_passages where document_id = %s", (document_id,))
            cursor.executemany(INSERT, rows)
            cursor.execute(
                "update public.source_documents set indexed_hash = %s where id = %s", (content_hash, document_id)
            )
        total += len(rows)
        if done % 100 == 0:
            print(f"{done} documents, {total} passages", flush=True)
    print(f"indexed {total} passages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
