
from pathlib import Path

import chromadb

from django.conf import settings

from .embeddings import (
    generate_embeddings,
    generate_query_embedding,
)


COLLECTION_NAME = "travelmate_documents"


def get_collection():
    """
    Create or connect to the persistent ChromaDB collection.
    """

    vector_db_path = Path(settings.BASE_DIR) / "vectorstore"
    vector_db_path.mkdir(parents=True, exist_ok=True)

    client = chromadb.PersistentClient(
        path=str(vector_db_path)
    )

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"}
    )

    return collection


def add_document_chunks(
    document_id,
    user_id,
    title,
    chunks
):
    """
    Generate embeddings and save document chunks in ChromaDB.
    """

    if not chunks:
        raise ValueError("No text chunks available.")

    collection = get_collection()

    embeddings = generate_embeddings(chunks)

    ids = [
        f"{document_id}_chunk_{index}"
        for index in range(len(chunks))
    ]

    metadatas = [
        {
            "document_id": str(document_id),
            "user_id": str(user_id),
            "title": title,
            "chunk_index": index,
        }
        for index in range(len(chunks))
    ]

    collection.upsert(
        ids=ids,
        documents=chunks,
        embeddings=embeddings,
        metadatas=metadatas,
    )

    return len(chunks)


def search_similar_chunks(
    query,
    user_id,
    top_k=5
):
    """
    Retrieve relevant chunks belonging to the current user.
    """

    if not query or not query.strip():
        return []

    collection = get_collection()

    if collection.count() == 0:
        return []

    query_embedding = generate_query_embedding(query)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(top_k, collection.count()),
        where={"user_id": str(user_id)},
        include=[
            "documents",
            "metadatas",
            "distances",
        ],
    )

    matches = []

    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    for document, metadata, distance in zip(
        documents,
        metadatas,
        distances
    ):
        matches.append({
            "text": document,
            "metadata": metadata,
            "distance": distance,
        })

    return matches


def delete_document_chunks(document_id):
    """
    Delete all vectors belonging to a document.
    """

    collection = get_collection()

    collection.delete(
        where={
            "document_id": str(document_id)
        }
    )

    return True
