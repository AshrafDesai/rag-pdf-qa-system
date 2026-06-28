"""
Embedding and ChromaDB vector store management.
"""
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
import os

_model = None
_client = None


def get_embedding_model():
    global _model
    if _model is None:
        _model = SentenceTransformer('all-MiniLM-L6-v2')
    return _model


def get_chroma_client(chroma_path="embeddings"):
    global _client
    if _client is None:
        os.makedirs(chroma_path, exist_ok=True)
        _client = chromadb.PersistentClient(path=chroma_path)
    return _client


def get_or_create_collection(collection_name, chroma_path="embeddings"):
    client = get_chroma_client(chroma_path)
    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"}
    )


def embed_and_store(chunks, collection_name, doc_id, chroma_path="embeddings"):
    """
    Embed chunks and store in ChromaDB.
    chunks: list of {chunk_id, text, page_num}
    """
    model = get_embedding_model()
    collection = get_or_create_collection(collection_name, chroma_path)

    texts = [c["text"] for c in chunks]
    embeddings = model.encode(texts, show_progress_bar=False).tolist()

    ids = [f"doc{doc_id}_chunk{c['chunk_id']}" for c in chunks]
    metadatas = [{"page_num": c["page_num"], "doc_id": doc_id} for c in chunks]

    collection.add(
        ids=ids,
        embeddings=embeddings,
        documents=texts,
        metadatas=metadatas
    )
    return len(chunks)


def retrieve_relevant_chunks(query, collection_name, chroma_path="embeddings", top_k=5):
    """
    Retrieve top-k relevant chunks for a query.
    Returns list of {text, page_num, distance, score}
    """
    model = get_embedding_model()
    collection = get_or_create_collection(collection_name, chroma_path)

    query_embedding = model.encode([query]).tolist()
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=min(top_k, collection.count())
    )

    chunks = []
    if results and results['documents']:
        for i, doc in enumerate(results['documents'][0]):
            distance = results['distances'][0][i]
            # Convert cosine distance to similarity score (0-1)
            score = max(0.0, 1.0 - distance)
            meta = results['metadatas'][0][i]
            chunks.append({
                "text": doc,
                "page_num": meta.get("page_num", 0),
                "score": round(score, 3)
            })

    return chunks


def delete_collection(collection_name, chroma_path="embeddings"):
    try:
        client = get_chroma_client(chroma_path)
        client.delete_collection(collection_name)
    except Exception:
        pass
