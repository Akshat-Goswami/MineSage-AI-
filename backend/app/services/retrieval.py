"""Shared project-scoped hybrid document retrieval for API search and chat."""
import itertools
import re
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.documents import Document, DocumentChunk, DocumentVersion, Embedding
from app.models.entities import Project
from app.services.embedding import embed


_LEXICAL_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "how", "in", "is", "it", "of", "on", "or", "the", "to", "was", "were", "what",
    "when", "where", "which", "who", "with",
}


def _partial_lexical_query(query: str):
    """Build an English tsquery requiring any two meaningful query terms.

    The normal full-text path remains all-terms-first. This narrower fallback helps
    natural-language questions find a passage when some query words are absent.
    """
    terms = list(dict.fromkeys(
        token for token in re.findall(r"[a-z]+", query.lower())
        if len(token) > 1 and token not in _LEXICAL_STOP_WORDS
    ))
    term_queries = [func.plainto_tsquery("english", term) for term in terms]
    if len(term_queries) < 2:
        return func.plainto_tsquery("english", query)
    paired = [term_queries[left].op("&&")(term_queries[right])
              for left, right in itertools.combinations(range(len(term_queries)), 2)]
    result = paired[0]
    for pair in paired[1:]:
        result = result.op("||")(pair)
    return result


def _deduplicate(rows: list[tuple[float, DocumentChunk, Document, DocumentVersion]], limit: int):
    rows.sort(key=lambda row: row[0], reverse=True)
    chosen = []
    token_sets = []
    for score, chunk, doc, version in rows:
        tokens = set(chunk.text.lower().split())
        duplicate = False
        for previous in token_sets:
            overlap = len(tokens & previous) / max(1, len(tokens | previous))
            if overlap >= 0.88:
                duplicate = True
                break
        if duplicate:
            continue
        chosen.append((score, chunk, doc, version))
        token_sets.append(tokens)
        if len(chosen) >= limit:
            break
    return chosen


def retrieve_project_chunks(db: Session, project: Project, query: str, *, limit: int | None = None, document_id: UUID | None = None, version_id: UUID | None = None):
    settings = get_settings()
    limit = max(1, min(limit or settings.assistant_top_k, 20))
    scope = [DocumentChunk.organization_id == project.organization_id, DocumentChunk.project_id == project.id,
             Document.status == "active", DocumentVersion.processing_status.in_(("completed", "partially_processed"))]
    if document_id:
        scope.append(DocumentChunk.document_id == document_id)
    if version_id:
        scope.append(DocumentChunk.document_version_id == version_id)

    if db.bind and db.bind.dialect.name == "postgresql":
        lexical_vector = func.to_tsvector("english", DocumentChunk.text)
        ts_query = func.plainto_tsquery("english", query)
        lexical_rows = db.execute(select(DocumentChunk.id, func.ts_rank_cd(lexical_vector, ts_query).label("score")).join(Document, Document.id == DocumentChunk.document_id).join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id).where(*scope, lexical_vector.op("@@")(ts_query)).order_by(text("score DESC")).limit(max(20, limit * 8))).all()
        if not lexical_rows:
            partial_query = _partial_lexical_query(query)
            lexical_rows = db.execute(select(DocumentChunk.id, func.ts_rank_cd(lexical_vector, partial_query).label("score")).join(Document, Document.id == DocumentChunk.document_id).join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id).where(*scope, lexical_vector.op("@@")(partial_query)).order_by(text("score DESC")).limit(max(20, limit * 8))).all()
        ranks: dict[UUID, float] = {}
        for index, row in enumerate(lexical_rows, 1):
            ranks[row.id] = 1 / (60 + index)
        mode = "lexical"
        if settings.embedding_provider != "local_hash":
            try:
                query_vector = embed([query])[0]
                semantic = db.execute(select(DocumentChunk.id, Embedding.vector.cosine_distance(query_vector).label("distance")).join(Document, Document.id == DocumentChunk.document_id).join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id).join(Embedding, Embedding.chunk_id == DocumentChunk.id).where(*scope, Embedding.model_name == settings.embedding_model, Embedding.dimensions == settings.embedding_dimensions).order_by(Embedding.vector.cosine_distance(query_vector)).limit(max(20, limit * 8))).all()
                for index, row in enumerate(semantic, 1):
                    ranks[row.id] = ranks.get(row.id, 0.0) + 1 / (60 + index)
                mode = "hybrid_semantic_lexical" if semantic else "lexical_no_compatible_vectors"
            except (RuntimeError, IndexError):
                mode = "lexical_embedding_fallback"
        if not ranks:
            return [], mode
        rows = db.execute(select(DocumentChunk, Document, DocumentVersion).join(Document, Document.id == DocumentChunk.document_id).join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id).where(DocumentChunk.id.in_(list(ranks)), *scope)).all()
        return _deduplicate([(ranks[chunk.id], chunk, doc, version) for chunk, doc, version in rows], limit), mode

    rows = db.execute(select(DocumentChunk, Document, DocumentVersion, Embedding).join(Document, Document.id == DocumentChunk.document_id).join(DocumentVersion, DocumentVersion.id == DocumentChunk.document_version_id).outerjoin(Embedding, (Embedding.chunk_id == DocumentChunk.id) & (Embedding.model_name == settings.embedding_model) & (Embedding.dimensions == settings.embedding_dimensions)).where(*scope)).all()
    terms = set(query.lower().split())
    result = []
    query_vector = None
    if settings.embedding_provider != "local_hash":
        try:
            query_vector = embed([query])[0]
        except (RuntimeError, IndexError):
            pass
    elif any(row[3] is not None for row in rows):
        query_vector = embed([query])[0]
    for chunk, doc, version, embedding in rows:
        tokens = set(chunk.text.lower().split())
        lexical = len(terms & tokens) / max(1, len(terms))
        score = lexical * 0.65
        if embedding and query_vector is not None:
            score += 0.35 * max(0.0, sum(a * b for a, b in zip(query_vector, embedding.vector)))
        if score > 0:
            result.append((score, chunk, doc, version))
    mode = "lexical_test_fallback" if settings.embedding_provider == "local_hash" else ("semantic_test_fallback" if query_vector is not None else "lexical_embedding_fallback")
    return _deduplicate(result, limit), mode


def retrieve_regulatory_passages(db: Session, query: str, *, limit: int = 4):
    from app.models.documents import RegulatoryDocument, RegulatoryProvision, RegulatoryVersion
    terms = set(query.lower().split())
    rows = db.execute(select(RegulatoryProvision, RegulatoryVersion, RegulatoryDocument)
        .join(RegulatoryVersion, RegulatoryVersion.id == RegulatoryProvision.regulatory_version_id)
        .join(RegulatoryDocument, RegulatoryDocument.id == RegulatoryVersion.regulatory_document_id)
        .where(RegulatoryVersion.verification_status.in_(("admin_reviewed", "source_verified")), RegulatoryVersion.approval_status == "approved")).all()
    matches = []
    for provision, version, source in rows:
        text_tokens = set(provision.text.lower().split())
        score = len(terms & text_tokens) / max(1, len(terms))
        if score:
            matches.append((score, provision, version, source))
    matches.sort(key=lambda row: row[0], reverse=True)
    return matches[:max(1, min(limit, 10))]
