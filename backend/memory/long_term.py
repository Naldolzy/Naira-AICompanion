"""
long_term.py — Long-term memory menggunakan vector database (ChromaDB) untuk NAIRA AI
Menyimpan fakta penting tentang user yang perlu diingat antar sesi
"""

import json
from typing import Optional

from backend.config import settings

# Import ChromaDB (opsional — kalau belum install, long-term memory di-skip)
try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings
    CHROMA_AVAILABLE = True
except ImportError:
    CHROMA_AVAILABLE = False
    print("[LongTermMemory] ChromaDB tidak tersedia. Install: pip install chromadb")


class LongTermMemory:
    """
    Vector database interface untuk menyimpan fakta penting tentang user.
    Menggunakan ChromaDB (lokal, tanpa server).
    """

    COLLECTION_NAME = "naira_facts"

    def __init__(self):
        self._client = None
        self._collection = None
        self._fact_counter = 0

        if CHROMA_AVAILABLE:
            try:
                self._client = chromadb.PersistentClient(
                    path=settings.VECTOR_DB_PATH,
                    settings=ChromaSettings(anonymized_telemetry=False),
                )
                self._collection = self._client.get_or_create_collection(
                    name=self.COLLECTION_NAME,
                    metadata={"description": "Fakta jangka panjang tentang user NAIRA"}
                )
                print(f"[LongTermMemory] Siap. {self._collection.count()} fakta tersimpan.")
            except Exception as e:
                print(f"[LongTermMemory] Gagal init ChromaDB: {e}")
                self._collection = None

    @property
    def is_available(self) -> bool:
        """Cek apakah long-term memory aktif."""
        return CHROMA_AVAILABLE and self._collection is not None

    def save_fact(self, fact: str, metadata: Optional[dict] = None) -> bool:
        """
        Simpan satu fakta baru tentang user.
        Contoh: "User bernama Naldo", "User kuliah software engineering"
        
        Return True jika berhasil.
        """
        if not self.is_available:
            print(f"[LongTermMemory] Skip simpan fakta (tidak tersedia): {fact}")
            return False

        try:
            self._fact_counter += 1
            doc_id = f"fact_{self._fact_counter:06d}"

            self._collection.add(
                documents=[fact],
                ids=[doc_id],
                metadatas=[metadata or {}],
            )
            print(f"[LongTermMemory] Fakta disimpan: {fact}")
            return True
        except Exception as e:
            print(f"[LongTermMemory] Gagal simpan fakta: {e}")
            return False

    def retrieve_relevant_facts(self, query: str, n_results: int = 3) -> list[str]:
        """
        Ambil top-N fakta yang paling relevan dengan query.
        Dipanggil sebelum kirim pesan ke LLM untuk inject context.
        """
        if not self.is_available or not query:
            return []

        try:
            count = self._collection.count()
            if count == 0:
                return []

            results = self._collection.query(
                query_texts=[query],
                n_results=min(n_results, count),
            )
            facts = results.get("documents", [[]])[0]
            return facts
        except Exception as e:
            print(f"[LongTermMemory] Gagal retrieve fakta: {e}")
            return []

    def get_all_facts(self) -> list[str]:
        """Ambil semua fakta tersimpan (untuk debug/tampilan)."""
        if not self.is_available:
            return []
        try:
            results = self._collection.get()
            return results.get("documents", [])
        except Exception as e:
            print(f"[LongTermMemory] Gagal ambil semua fakta: {e}")
            return []

    def fact_count(self) -> int:
        """Jumlah fakta yang tersimpan."""
        if not self.is_available:
            return 0
        try:
            return self._collection.count()
        except Exception:
            return 0

    def format_context_injection(self, facts: list[str]) -> str:
        """
        Format fakta-fakta menjadi blok teks untuk disisipkan ke context LLM.
        """
        if not facts:
            return ""
        facts_text = "\n".join(f"- {f}" for f in facts)
        return f"\n[Fakta yang kamu ingat tentang user ini]\n{facts_text}\n"


# Singleton instance
_long_term_memory = LongTermMemory()


def get_long_term_memory() -> LongTermMemory:
    """Ambil instance long-term memory global."""
    return _long_term_memory
