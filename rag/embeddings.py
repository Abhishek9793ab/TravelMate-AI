
_model = None


def get_embedding_model():
    """
    Load SentenceTransformer only when embeddings are actually needed.
    This prevents PyTorch from loading during Django startup.
    """
    global _model

    if _model is None:
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer("all-MiniLM-L6-v2")

    return _model


def generate_embeddings(texts):
    """
    Generate normalized embeddings for a list of text chunks.
    """
    if not texts:
        return []

    model = get_embedding_model()

    embeddings = model.encode(
        texts,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )

    return embeddings.tolist()


def generate_query_embedding(query):
    """
    Generate embedding for a single user query.
    """
    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    model = get_embedding_model()

    embedding = model.encode(
        query.strip(),
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )

    return embedding.tolist()
