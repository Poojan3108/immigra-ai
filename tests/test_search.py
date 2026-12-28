import uuid

import psycopg
import pytest

from app.db import admin_connection, user_transaction
from app.search import MAX_PASSAGES_PER_DOCUMENT, OVERLAP_CHARACTERS, PASSAGE_CHARACTERS, PENDING, search, split_passages


def test_short_text_stays_whole():
    assert split_passages("One rule.") == ["One rule."]


def test_long_text_splits_within_the_limit_and_keeps_every_sentence():
    sentences = [f"Sentence number {index} of the rule." for index in range(400)]

    passages = split_passages(" ".join(sentences))

    assert len(passages) > 1
    assert all(len(passage) <= PASSAGE_CHARACTERS + OVERLAP_CHARACTERS for passage in passages)
    joined = " ".join(passages)
    assert all(sentence in joined for sentence in sentences)


def test_neighbouring_passages_overlap():
    passages = split_passages(" ".join(f"Sentence number {index} of the rule." for index in range(400)))

    assert passages[0][-OVERLAP_CHARACTERS:] in passages[1]


def test_one_overlong_sentence_is_still_cut_to_fit():
    passages = split_passages("x" * (PASSAGE_CHARACTERS * 3))

    assert all(len(passage) <= PASSAGE_CHARACTERS for passage in passages)
    assert sum(len(passage) for passage in passages) >= PASSAGE_CHARACTERS * 3


@pytest.mark.integration
def test_search_returns_citations_status_and_links():
    results = search(str(uuid.uuid4()), "How does Temporary Protected Status designation work?")

    assert results
    assert any(result.citation == "8 U.S.C. 1254a" for result in results)
    for result in results:
        assert result.url.startswith("https://")
        assert result.legal_status in {"in_effect", "proposed", "final_not_effective"}
        assert result.body


@pytest.mark.integration
def test_search_handles_questions_with_no_usable_words():
    assert isinstance(search(str(uuid.uuid4()), "?!"), list)


@pytest.mark.integration
def test_users_cannot_change_passages():
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with user_transaction(str(uuid.uuid4())) as connection:
            connection.execute("delete from public.source_passages")


@pytest.mark.integration
def test_every_document_is_indexed():
    with admin_connection() as connection:
        missing = connection.execute(
            "select count(*) from public.source_documents where indexed_hash is distinct from content_hash"
        ).fetchone()[0]

    assert missing == 0


@pytest.mark.integration
def test_law_in_effect_and_pending_rules_are_never_mixed():
    question = "Will F-1 students get a fixed period of admission instead of duration of status?"

    in_effect = search(str(uuid.uuid4()), question)
    pending = search(str(uuid.uuid4()), question, statuses=PENDING)

    assert {result.legal_status for result in in_effect} == {"in_effect"}
    assert pending
    assert {result.legal_status for result in pending} <= set(PENDING)


@pytest.mark.integration
def test_one_document_fills_at_most_two_result_slots():
    results = search(str(uuid.uuid4()), "duration of status fixed admission period", statuses=PENDING)

    citations = [result.citation for result in results]
    assert max(citations.count(citation) for citation in citations) <= MAX_PASSAGES_PER_DOCUMENT
