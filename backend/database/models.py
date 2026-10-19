"""
models.py — SQLAlchemy ORM models untuk NAIRA AI
Skema database: chat log, user profile, session metadata
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, Float, Boolean, ForeignKey
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class UserProfile(Base):
    """
    Profil user yang diingat NAIRA.
    Data ini bisa diisi manual atau diisi otomatis saat percakapan.
    """
    __tablename__ = "user_profiles"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(100), unique=True, nullable=False, default="user")
    display_name = Column(String(200), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relasi ke chat sessions
    sessions = relationship("ChatSession", back_populates="user")

    def __repr__(self) -> str:
        return f"<UserProfile username={self.username}>"


class ChatSession(Base):
    """
    Satu sesi percakapan (bisa satu hari, satu login, dsb).
    """
    __tablename__ = "chat_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id"), nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)
    message_count = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)

    # Relasi
    user = relationship("UserProfile", back_populates="sessions")
    messages = relationship("ChatMessage", back_populates="session")

    def __repr__(self) -> str:
        return f"<ChatSession id={self.id} messages={self.message_count}>"


class ChatMessage(Base):
    """
    Satu pesan dalam percakapan (user atau NAIRA).
    """
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("chat_sessions.id"), nullable=False)
    role = Column(String(20), nullable=False)  # "user" atau "assistant"
    content = Column(Text, nullable=False)
    emotion = Column(String(50), nullable=True)  # Emotion tag dari NAIRA response
    audio_path = Column(String(500), nullable=True)  # Path file audio TTS (jika ada)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relasi
    session = relationship("ChatSession", back_populates="messages")

    def __repr__(self) -> str:
        return f"<ChatMessage role={self.role} len={len(self.content)}>"


class MemoryFact(Base):
    """
    Fakta long-term yang disimpan NAIRA tentang user.
    Ini adalah mirror/cache dari vector DB untuk akses cepat via SQL.
    """
    __tablename__ = "memory_facts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id"), nullable=True)
    fact_text = Column(Text, nullable=False)
    source_session_id = Column(Integer, ForeignKey("chat_sessions.id"), nullable=True)
    confidence = Column(Float, default=1.0)  # 0.0–1.0 seberapa yakin fakta ini benar
    created_at = Column(DateTime, default=datetime.utcnow)
    last_accessed_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)

    def __repr__(self) -> str:
        return f"<MemoryFact '{self.fact_text[:50]}...'>"
