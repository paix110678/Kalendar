from fastapi import APIRouter, Depends, HTTPException, Query, status, Request
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import database
from security import require_authenticated, AccountContext
import json
from cryptography.fernet import Fernet
import os
import base64
from pathlib import Path

router = APIRouter(prefix="/api/notes", tags=["notes"])

# Encryption key management
ENCRYPTION_KEY_FILE = os.path.join(os.path.dirname(database.get_active_db_file()), ".notes_key")
print(f"[NOTES] Encryption key file location: {ENCRYPTION_KEY_FILE}")

def _load_or_create_key():
    """Load encryption key from file or create a new one"""
    if os.path.exists(ENCRYPTION_KEY_FILE):
        print(f"[NOTES] Loading encryption key from {ENCRYPTION_KEY_FILE}")
        try:
            with open(ENCRYPTION_KEY_FILE, 'r') as f:
                key_str = f.read().strip()
                if key_str:
                    # Validate that it's a valid Fernet key
                    Fernet(key_str.encode() if isinstance(key_str, str) else key_str)
                    print(f"[NOTES] Successfully loaded key from file")
                    return key_str.encode() if isinstance(key_str, str) else key_str
        except Exception as e:
            print(f"[NOTES] Failed to load key from file: {e}")
    
    # Generate new key
    print("[NOTES] Generating new encryption key")
    new_key = Fernet.generate_key()
    new_key_str = new_key.decode()
    
    # Save it
    try:
        os.makedirs(os.path.dirname(ENCRYPTION_KEY_FILE), exist_ok=True)
        with open(ENCRYPTION_KEY_FILE, 'w') as f:
            f.write(new_key_str)
        print(f"[NOTES] Saved encryption key to {ENCRYPTION_KEY_FILE}")
        os.chmod(ENCRYPTION_KEY_FILE, 0o600)  # Make it readable only by owner
    except Exception as e:
        print(f"[NOTES] WARNING: Could not save key to file: {e}")
    
    return new_key

# Try to load from env first, otherwise use file-based approach
ENCRYPTION_KEY_STR = os.environ.get("NOTES_ENCRYPTION_KEY", None)
if ENCRYPTION_KEY_STR:
    print(f"[NOTES] Using NOTES_ENCRYPTION_KEY from environment")
    ENCRYPTION_KEY = ENCRYPTION_KEY_STR.encode() if isinstance(ENCRYPTION_KEY_STR, str) else ENCRYPTION_KEY_STR
else:
    print(f"[NOTES] NOTES_ENCRYPTION_KEY not in environment, using file-based key")
    ENCRYPTION_KEY = _load_or_create_key()

try:
    cipher_suite = Fernet(ENCRYPTION_KEY)
    print("[NOTES] Cipher suite initialized successfully")
except Exception as e:
    print(f"[NOTES] ERROR initializing cipher suite: {e}")
    print(f"[NOTES] Key type: {type(ENCRYPTION_KEY)}, Key length: {len(ENCRYPTION_KEY) if ENCRYPTION_KEY else 0}")
    raise


class NotePayload(BaseModel):
    title: str
    content: str
    priority: int  # 1=low, 2=medium, 3=high
    reminder_date: Optional[str] = None  # ISO format
    user_id: int


class NoteResponse(BaseModel):
    id: int
    title: str
    content: str
    priority: int
    reminder_date: Optional[str]
    user_id: int
    created_at: str
    updated_at: str


def _encrypt(text: str) -> str:
    try:
        encrypted = cipher_suite.encrypt(text.encode())
        result = encrypted.decode()
        print(f"[NOTES] Encrypted '{text[:20]}...' -> {result[:30]}...")
        return result
    except Exception as e:
        print(f"[NOTES] ENCRYPTION ERROR: {e}")
        raise


def _decrypt(encrypted_text: str) -> str:
    try:
        if isinstance(encrypted_text, str):
            encrypted_text = encrypted_text.encode()
        decrypted = cipher_suite.decrypt(encrypted_text)
        result = decrypted.decode()
        print(f"[NOTES] Decrypted {str(encrypted_text)[:30]}... -> '{result[:20]}...'")
        return result
    except Exception as e:
        print(f"[NOTES] DECRYPTION ERROR for '{encrypted_text[:50] if encrypted_text else 'None'}...': {e}")
        import traceback
        traceback.print_exc()
        raise


def _init_notes_table():
    conn = database.get_db_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 1,
            reminder_date TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
    conn.commit()
    conn.close()


@router.on_event("startup")
async def startup_event():
    _init_notes_table()


@router.post("/create", status_code=status.HTTP_201_CREATED)
async def create_note(note: NotePayload, actor: AccountContext = Depends(require_authenticated)):
    print(f"[NOTES] Create note request received")
    print(f"[NOTES] Title: {note.title} (type: {type(note.title)})")
    print(f"[NOTES] Content: {note.content} (type: {type(note.content)})")
    print(f"[NOTES] Priority: {note.priority} (type: {type(note.priority)})")
    print(f"[NOTES] Reminder: {note.reminder_date}")
    print(f"[NOTES] User ID: {note.user_id} (type: {type(note.user_id)})")
    print(f"[NOTES] Actor: {actor.id} ({actor.display_name})")
    
    conn = database.get_db_connection()
    try:
        print(f"[NOTES] Encrypting title...")
        encrypted_title = _encrypt(note.title)
        print(f"[NOTES] Encrypting content...")
        encrypted_content = _encrypt(note.content)
        print(f"[NOTES] Encryption complete, inserting into database...")
        
        cursor = conn.execute(
            """
            INSERT INTO notes (user_id, title, content, priority, reminder_date, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (note.user_id, encrypted_title, encrypted_content, note.priority, note.reminder_date),
        )
        conn.commit()
        note_id = cursor.lastrowid
        print(f"[NOTES] Note created successfully with ID: {note_id}")
        
        return {
            "id": note_id,
            "title": note.title,
            "content": note.content,
            "priority": note.priority,
            "reminder_date": note.reminder_date,
            "user_id": note.user_id,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }
    except Exception as e:
        print(f"[NOTES] ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/user/{user_id}")
async def get_user_notes(user_id: int, actor: AccountContext = Depends(require_authenticated)):
    print(f"[NOTES] Get notes request for user: {user_id}")
    print(f"[NOTES] Actor: {actor.id} ({actor.display_name})")
    
    conn = database.get_db_connection()
    try:
        notes = conn.execute(
            "SELECT * FROM notes WHERE user_id = ? ORDER BY priority DESC, created_at DESC",
            (user_id,),
        ).fetchall()
        
        print(f"[NOTES] Found {len(notes)} notes for user {user_id}")
        
        result = []
        for note in notes:
            try:
                print(f"[NOTES] Processing note {note['id']}: title_encrypted={note['title'][:30]}..., content_encrypted={note['content'][:30]}...")
                decrypted_title = _decrypt(note["title"])
                decrypted_content = _decrypt(note["content"])
                print(f"[NOTES] Successfully decrypted note {note['id']}")
            except Exception as decrypt_err:
                print(f"[NOTES] Decryption error for note {note['id']}: {decrypt_err}")
                import traceback
                traceback.print_exc()
                # Provide fallback instead of skipping
                decrypted_title = "[Verschlüsselung fehlgeschlagen]"
                decrypted_content = ""
                continue  # Skip this note if decryption fails
            
            result.append({
                "id": note["id"],
                "title": decrypted_title,
                "content": decrypted_content,
                "priority": note["priority"],
                "reminder_date": note["reminder_date"],
                "user_id": note["user_id"],
                "created_at": note["created_at"],
                "updated_at": note["updated_at"],
            })
        
        print(f"[NOTES] Returning {len(result)} successfully decrypted notes")
        return result
    except Exception as e:
        print(f"[NOTES] ERROR fetching notes: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.delete("/{note_id}")
async def delete_note(note_id: int, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        conn.commit()
        return {"status": "deleted"}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.put("/{note_id}")
async def update_note(note_id: int, note: NotePayload, actor: AccountContext = Depends(require_authenticated)):
    conn = database.get_db_connection()
    try:
        encrypted_title = _encrypt(note.title)
        encrypted_content = _encrypt(note.content)
        
        conn.execute(
            """
            UPDATE notes
            SET title = ?, content = ?, priority = ?, reminder_date = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (encrypted_title, encrypted_content, note.priority, note.reminder_date, note_id),
        )
        conn.commit()
        
        return {
            "id": note_id,
            "title": note.title,
            "content": note.content,
            "priority": note.priority,
            "reminder_date": note.reminder_date,
            "user_id": note.user_id,
            "updated_at": datetime.now().isoformat(),
        }
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()
