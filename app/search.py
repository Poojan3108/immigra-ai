"""Finds official passages for a question. The embedding model runs here, so questions stay on our server."""
import re
from dataclasses import dataclass
from functools import lru_cache

from fastembed import TextEmbedding

from app.db import user_transaction

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
PASSAGE_CHARACTERS = 1500
OVERLAP_CHARACTERS = 200
CANDIDATES = 80
# One long document mustn't fill every result slot.
MAX_PASSAGES_PER_DOCUMENT = 2
IN_EFFECT = ("in_effect",)
PENDING = ("proposed", "final_not_effective")
# The standard constant for reciprocal rank fusion, which merges the two rankings.
RANK_CONSTANT = 60
_SENTENCE_END = re.compile(r"(?<=[.;:])\s+")

_SEARCH = """
with by_meaning as (
    select p.id, row_number() over (order by p.embedding operator(extensions.<=>) %(vector)s::extensions.vector) as rank
    from public.source_passages p
    join public.source_documents d on d.id = p.document_id
    where d.legal_status = any(%(statuses)s) and d.duplicate_of is null
    order by p.embedding operator(extensions.<=>) %(vector)s::extensions.vector
    limit %(candidates)s
),
by_words as (
    select p.id, row_number() over (order by ts_rank_cd(p.search_text, q.query) desc) as rank
    from public.source_passages p
    join public.source_documents d on d.id = p.document_id,
        (select replace(plainto_tsquery('english', %(question)s)::text, '&', '|')::tsquery as query) q
    where p.search_text @@ q.query and d.legal_status = any(%(statuses)s) and d.duplicate_of is null
    order by ts_rank_cd(p.search_text, q.query) desc
    limit %(candidates)s
),
merged as (
    select id, sum(1.0 / (%(rank_constant)s + rank)) as score
    from (select * from by_meaning union all select * from by_words) ranked
    group by id
),
ranked as (
    select d.citation, d.title, d.url, d.legal_status, d.source_as_of, p.body, m.score,
        row_number() over (partition by p.document_id order by m.score desc) as within_document
    from merged m
    join public.source_passages p on p.id = m.id
    join public.source_documents d on d.id = p.document_id
)
select citation, title, url, legal_status, source_as_of, body, score
from ranked
where within_document <= %(per_document)s
order by score desc
limit %(limit)s
"""


@dataclass
class Passage:
    citation: str
    title: str
    url: str
    legal_status: str
    source_as_of: object
    body: str
    score: float


def split_passages(body: str) -> list[str]:
    """Splits at sentence or clause ends, overlapping so a rule isn't cut off from its context."""
    if len(body) <= PASSAGE_CHARACTERS:
        return [body]
    passages, current = [], ""
    for sentence in _SENTENCE_END.split(body):
        # A single overlong sentence is cut hard, since a passage has to fit the model.
        while len(sentence) > PASSAGE_CHARACTERS:
            if current:
                passages.append(current)
                current = ""
            passages.append(sentence[:PASSAGE_CHARACTERS])
            sentence = sentence[PASSAGE_CHARACTERS - OVERLAP_CHARACTERS :]
        if current and len(current) + len(sentence) + 1 > PASSAGE_CHARACTERS:
            passages.append(current)
            current = current[-OVERLAP_CHARACTERS:]
        current = f"{current} {sentence}".strip()
    if current:
        passages.append(current)
    return passages


@lru_cache(maxsize=1)
def _model() -> TextEmbedding:
    return TextEmbedding(EMBEDDING_MODEL)


def vector_literal(values) -> str:
    return "[" + ",".join(f"{float(value):.6f}" for value in values) + "]"


def embed_passages(texts: list[str]) -> list[str]:
    return [vector_literal(vector) for vector in _model().passage_embed(texts)]


def search(user_id: str, question: str, limit: int = 8, statuses: tuple[str, ...] = IN_EFFECT) -> list[Passage]:
    """Searches one kind of source at a time, so pending rules are never mixed into the law in effect."""
    vector = vector_literal(next(iter(_model().query_embed(question))))
    params = {
        "vector": vector,
        "question": question,
        "candidates": CANDIDATES,
        "rank_constant": RANK_CONSTANT,
        "limit": limit,
        "statuses": list(statuses),
        "per_document": MAX_PASSAGES_PER_DOCUMENT,
    }
    with user_transaction(user_id) as connection:
        return [Passage(*row) for row in connection.execute(_SEARCH, params).fetchall()]
