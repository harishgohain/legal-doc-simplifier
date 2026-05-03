import requests
from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.utils import embedding_functions
from tqdm import tqdm

CHROMA_COLLECTION = "insightlaw_api_docs"
chroma_client = chromadb.PersistentClient("../chroma_db")
embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(model_name="all-MiniLM-L6-v2")
collection = chroma_client.get_or_create_collection(CHROMA_COLLECTION, embedding_function=embedding_fn)

model = SentenceTransformer("all-MiniLM-L6-v2")

# Example: Ingest Constitution Article 1 and IPC Section 1
api_base = "https://insightlaw.in"
endpoints = [
    "/api/constitution/article/1",
    "/api/ipc/section/1"
]

def fetch_and_ingest(endpoint):
    url = api_base + endpoint
    resp = requests.get(url)
    if resp.status_code == 200:
        data = resp.json()
        # Try to extract text content
        text = data.get("text") or data.get("content") or str(data)
        doc_id = endpoint
        embedding = model.encode([text])[0]
        collection.add(documents=[text], embeddings=[embedding], ids=[doc_id], metadatas=[{"source": endpoint}])
        print(f"Ingested: {endpoint}")
    else:
        print(f"Failed to fetch {endpoint}: {resp.status_code}")

# Ingest a range of constitution articles and IPC sections
# Ingest Constitution Articles 1-20
for i in tqdm(range(1, 21), desc="Constitution Articles"):
    fetch_and_ingest(f"/api/constitution/article/{i}")

# Ingest IPC Sections 1-20
for i in tqdm(range(1, 21), desc="IPC Sections"):
    fetch_and_ingest(f"/api/ipc/section/{i}")

# Ingest BNS Sections 1-20
for i in tqdm(range(1, 21), desc="BNS Sections"):
    fetch_and_ingest(f"/api/bns/section/{i}")

print("Bulk ingestion complete.")

if __name__ == "__main__":
    for ep in endpoints:
        fetch_and_ingest(ep)
    print("Ingestion complete.")
