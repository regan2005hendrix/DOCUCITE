import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main


class FakeStorageBucket:
    def __init__(self, files: dict[str, bytes], events: list[str]):
        self.files = files
        self.events = events

    def create_signed_upload_url(self, path: str):
        self.events.append(f"sign:{path}")
        return {"path": path, "token": "signed-token", "signed_url": f"https://example.test/{path}"}

    def upload(self, path: str, data: bytes, file_options=None):
        self.events.append(f"upload:{path}")
        self.files[path] = data
        return {"path": path}

    def download(self, path: str) -> bytes:
        self.events.append(f"download:{path}")
        if path not in self.files:
            raise RuntimeError("Object not found")
        return self.files[path]

    def remove(self, paths: list[str]):
        for p in paths:
            self.events.append(f"storage_remove:{p}")
            self.files.pop(p, None)
        return paths


class FakeQuery:
    def __init__(self, table_name: str, tables: dict[str, list[dict]], events: list[str]):
        self.table_name = table_name
        self.tables = tables
        self.events = events
        self._op = None
        self._payload = None
        self._filters: list[tuple[str, object]] = []

    def select(self, *_):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload, on_conflict=None):
        self._op = "upsert"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col: str, val: object):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col: str, vals: list[object]):
        self._filters.append(("in", col, set(vals)))
        return self

    def ilike(self, col: str, pattern: str):
        self._filters.append(("ilike", col, pattern.strip("%").lower()))
        return self

    def limit(self, *_args):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def _matches(self, row: dict) -> bool:
        for op, col, val in self._filters:
            if op == "eq" and row.get(col) != val:
                return False
            if op == "in" and row.get(col) not in val:
                return False
            if op == "ilike" and val not in str(row.get(col, "")).lower():
                return False
        return True

    def execute(self):
        rows = self.tables[self.table_name]
        if self._op == "select":
            matched = [r for r in rows if self._matches(r)]
            return SimpleNamespace(data=matched)
        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for item in items:
                row = dict(item)
                row.setdefault("id", str(uuid.uuid4()))
                rows.append(row)
                inserted.append(row)
            return SimpleNamespace(data=inserted)
        if self._op == "upsert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            upserted = []
            for item in items:
                row = dict(item)
                idx = next((i for i, r in enumerate(rows) if r.get("id") == row.get("id")), None)
                if idx is not None:
                    rows[idx] = row
                else:
                    rows.append(row)
                upserted.append(row)
            return SimpleNamespace(data=upserted)
        if self._op == "delete":
            self.events.append(f"db_delete:{self.table_name}")
            deleted = [r for r in rows if self._matches(r)]
            kept = [r for r in rows if not self._matches(r)]
            self.tables[self.table_name] = kept
            return SimpleNamespace(data=deleted)
        return SimpleNamespace(data=[])


USER_A_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
USER_B_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class FakeAuth:
    def get_user(self, token: str):
        if token == "token-user-a":
            return SimpleNamespace(user=SimpleNamespace(id=USER_A_ID, email="a@example.com"))
        if token == "token-user-b":
            return SimpleNamespace(user=SimpleNamespace(id=USER_B_ID, email="b@example.com"))
        raise RuntimeError("Invalid token")


class FakeDB:
    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.tables: dict[str, list[dict]] = {"documents": [], "document_chunks": [], "chats": []}
        self.events: list[str] = []
        self.hits: list[dict] = []
        self.rpc_calls: list[dict] = []
        self.storage_bucket = FakeStorageBucket(self.files, self.events)
        self.storage = SimpleNamespace(from_=lambda _bucket: self.storage_bucket)
        self.auth = FakeAuth()

    def table(self, name: str):
        return FakeQuery(name, self.tables, self.events)

    def rpc(self, _name: str, params: dict):
        self.rpc_calls.append(params)
        doc_id = params.get("filter_document_id")
        doc_ids = set(params.get("filter_document_ids") or [])
        file_types = set(params.get("filter_file_types") or [])
        filtered = []
        for hit in self.hits:
            if doc_id or doc_ids or file_types:
                if doc_id and hit.get("document_id") == doc_id:
                    filtered.append(hit)
                elif doc_ids and hit.get("document_id") in doc_ids:
                    filtered.append(hit)
                elif file_types and hit.get("file_type") in file_types:
                    filtered.append(hit)
            else:
                filtered.append(hit)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=filtered))


class FakeAI:
    def __init__(self, reply_text: str = ""):
        self.reply_text = reply_text
        self.embed_calls = 0
        self.fail_embed_once = False

        class Models:
            def __init__(self, parent):
                self.parent = parent

            def embed_content(self, model, contents, config):
                self.parent.embed_calls += 1
                if self.parent.fail_embed_once:
                    self.parent.fail_embed_once = False
                    raise RuntimeError("429 RESOURCE_EXHAUSTED")
                embs = []
                for idx, _ in enumerate(contents):
                    vec = [0.0] * 768
                    if idx == 0:
                        vec[0], vec[1] = 3.0, 4.0
                    embs.append(SimpleNamespace(values=vec))
                return SimpleNamespace(embeddings=embs)

            def generate_content(self, model, contents, config):
                return SimpleNamespace(text=self.parent.reply_text)

        self.models = Models(self)


def setup_fakes(monkeypatch, reply_text: str = ""):
    db = FakeDB()
    ai = FakeAI(reply_text=reply_text)
    monkeypatch.setattr(main, "services", lambda: (db, ai))
    client = TestClient(main.app)
    client.headers["Authorization"] = "Bearer token-user-a"
    return db, ai, client


def test_new_user_cannot_see_or_query_other_users_documents_or_chats(monkeypatch):
    db, _, client_a = setup_fakes(monkeypatch, reply_text="Private fact [S1].")
    anon = TestClient(main.app)

    assert anon.get("/health").status_code == 200
    assert anon.get("/documents").status_code == 401
    assert anon.get("/chats").status_code == 401
    assert anon.post("/ask", json={"question": "What is in the doc?"}).status_code == 401

    # User A uploads a document and saves a chat.
    signed = client_a.post("/uploads/sign", json={"file_name": "secret_a.txt"}).json()
    db.files[signed["path"]] = b"User A confidential budget is 9999."
    ing = client_a.post("/ingest", json={"file_name": "secret_a.txt", "storage_path": signed["path"]})
    assert ing.status_code == 200
    doc_a_id = ing.json()["document_id"]
    chat_a_id = "11111111-1111-4111-8111-111111111111"
    assert client_a.put(f"/chats/{chat_a_id}", json={"title": "A chat", "messages": [{"role": "user", "text": "hi"}]}).status_code == 200

    # User B signs in: must see empty library, empty chats, and cannot access User A's data.
    headers_b = {"Authorization": "Bearer token-user-b"}
    assert anon.get("/documents", headers=headers_b).json() == []
    assert anon.get("/chats", headers=headers_b).json() == []
    assert anon.delete(f"/documents/{doc_a_id}", headers=headers_b).status_code == 404
    ask_b = anon.post("/ask", json={"question": "What is the confidential budget?"}, headers=headers_b)
    assert ask_b.status_code == 200
    assert ask_b.json()["citations"] == []
    assert "couldn't find" in ask_b.json()["answer"].lower()


def test_sign_upload_uses_ascii_storage_key_for_unicode_filename(monkeypatch):
    db, _, client = setup_fakes(monkeypatch)

    res = client.post("/uploads/sign", json={"file_name": "résumé #1.txt"})
    assert res.status_code == 200
    body = res.json()
    assert body["path"].startswith("uploads/")
    assert body["path"].endswith("/file.txt")
    assert body["path"].isascii()
    assert "#" not in body["path"]

    db.files[body["path"]] = b"Hello world"
    ingest = client.post("/ingest", json={"file_name": "résumé #1.txt", "storage_path": body["path"]})
    assert ingest.status_code == 200
    assert db.tables["documents"][0]["file_name"] == "résumé #1.txt"


def test_ingest_rejects_path_traversal_storage_path(monkeypatch):
    _, _, client = setup_fakes(monkeypatch)
    res = client.post("/ingest", json={"file_name": "doc.pdf", "storage_path": "uploads/../secret/doc.pdf"})
    assert res.status_code == 400


def test_ingest_removes_storage_object_on_parse_failure(monkeypatch):
    db, _, client = setup_fakes(monkeypatch)
    signed = client.post("/uploads/sign", json={"file_name": "empty.txt"}).json()
    db.files[signed["path"]] = b"   \n   "

    res = client.post("/ingest", json={"file_name": "empty.txt", "storage_path": signed["path"]})

    assert res.status_code == 422
    assert signed["path"] not in db.files


def test_multipart_ingest_rejects_bad_extension_before_storage_upload(monkeypatch):
    db, _, client = setup_fakes(monkeypatch)

    res = client.post("/ingest", files={"file": ("payload.exe", b"MZ...", "application/octet-stream")})

    assert res.status_code == 400
    assert db.files == {}


def test_ask_preserves_natural_not_found_reply_without_citations(monkeypatch):
    db, _, client = setup_fakes(monkeypatch, reply_text="The provided documents do not mention pricing.")
    db.tables["documents"] = [{"id": "d1", "user_id": USER_A_ID, "file_name": "a.txt", "file_type": "txt"}]
    db.hits = [{"id": "1", "document_id": "d1", "file_name": "a.txt", "file_type": "txt", "content": "Unrelated.", "location_label": "Document", "similarity": 0.35}]

    res = client.post("/ask", json={"question": "What is the price?"})

    assert res.status_code == 200
    assert res.json() == {"answer": "The provided documents do not mention pricing.", "citations": []}


def test_ask_rejects_ungrounded_factual_reply_without_citations(monkeypatch):
    db, _, client = setup_fakes(monkeypatch, reply_text="The refund window is 30 days.")
    db.tables["documents"] = [{"id": "d1", "user_id": USER_A_ID, "file_name": "a.txt", "file_type": "txt"}]
    db.hits = [{"id": "1", "document_id": "d1", "file_name": "a.txt", "file_type": "txt", "content": "Unrelated.", "location_label": "Document", "similarity": 0.35}]

    res = client.post("/ask", json={"question": "What is the refund window?"})

    assert res.status_code == 200
    assert res.json()["answer"] == "I couldn't verify an answer with citations from these documents."
    assert res.json()["citations"] == []


def test_ask_normalizes_grouped_citations_and_validates_all_keys(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch, reply_text="Growth was 10% [S1, S2].")
    db.tables["documents"] = [{"id": "d1", "user_id": USER_A_ID, "file_name": "a.txt", "file_type": "txt"}]
    db.hits = [
        {"id": "1", "document_id": "d1", "file_name": "a.txt", "file_type": "txt", "content": "First.", "location_label": "Sec 1", "similarity": 0.8},
        {"id": "2", "document_id": "d1", "file_name": "a.txt", "file_type": "txt", "content": "Second.", "location_label": "Sec 2", "similarity": 0.7},
    ]

    res = client.post("/ask", json={"question": "What was growth?"})
    assert res.status_code == 200
    body = res.json()
    assert [c["key"] for c in body["citations"]] == ["S1", "S2"]

    ai.reply_text = "Growth was 10% [S1, S99]."
    bad = client.post("/ask", json={"question": "What was growth?"}).json()
    assert bad["answer"] == "I couldn't verify an answer with citations from these documents."
    assert bad["citations"] == []


def test_embed_retries_on_transient_error_and_guards_zero_vector(monkeypatch):
    monkeypatch.setattr(main.time, "sleep", lambda *_: None)
    ai = FakeAI()
    ai.fail_embed_once = True

    vectors = main.embed(ai, ["hello", "zeros"], "RETRIEVAL_DOCUMENT")

    assert ai.embed_calls == 2
    assert round(vectors[0][0], 4) == 0.6
    assert round(vectors[0][1], 4) == 0.8
    assert vectors[1][0] == 0.0


def test_delete_document_deletes_db_before_storage(monkeypatch):
    db, _, client = setup_fakes(monkeypatch)
    doc_id = "11111111-1111-4111-8111-111111111111"
    storage_path = f"uploads/{USER_A_ID}/11111111-1111-4111-8111-111111111111/file.txt"
    db.tables["documents"].append({"id": doc_id, "user_id": USER_A_ID, "file_name": "a.txt", "file_type": "txt", "storage_path": storage_path})
    db.files[storage_path] = b"hello"

    res = client.delete(f"/documents/{doc_id}")

    assert res.status_code == 200
    assert db.events.index("db_delete:documents") < db.events.index(f"storage_remove:{storage_path}")


def test_ask_falls_back_when_primary_model_unavailable(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch)
    db.tables["documents"] = [{"id": "d1", "user_id": USER_A_ID, "file_name": "a.txt", "file_type": "txt"}]
    db.hits = [{"id": "1", "document_id": "d1", "file_name": "a.txt", "file_type": "txt", "content": "Fact.", "location_label": "Sec 1", "similarity": 0.9}]
    seen_models = []

    def generate_content(model, contents, config):
        seen_models.append(model)
        if model == "gemini-3.8-flash":
            raise RuntimeError("503 UNAVAILABLE")
        return SimpleNamespace(text="Fact verified [S1].")

    monkeypatch.setenv("GEMINI_CHAT_MODEL", "gemini-3.8-flash")
    monkeypatch.setattr(ai.models, "generate_content", generate_content)

    res = client.post("/ask", json={"question": "What is the fact?"})

    assert res.status_code == 200
    assert res.json()["answer"] == "Fact verified [S1]."
    assert seen_models == ["gemini-3.8-flash", "gemini-3-flash-preview"]


def test_ask_returns_503_when_all_models_unavailable(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch)
    db.tables["documents"] = [{"id": "d1", "user_id": USER_A_ID, "file_name": "a.txt", "file_type": "txt"}]
    db.hits = [{"id": "1", "document_id": "d1", "file_name": "a.txt", "file_type": "txt", "content": "Fact.", "location_label": "Sec 1", "similarity": 0.9}]

    def always_fail(model, contents, config):
        raise RuntimeError("503 UNAVAILABLE")

    monkeypatch.setattr(ai.models, "generate_content", always_fail)

    res = client.post("/ask", json={"question": "What is the fact?"})

    assert res.status_code == 503


def test_ask_filters_by_multiple_documents_and_file_types(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch)
    d1 = "11111111-1111-4111-8111-111111111111"
    d2 = "22222222-2222-4222-8222-222222222222"
    d3 = "33333333-3333-4333-8333-333333333333"
    db.tables["documents"] = [
        {"id": d1, "user_id": USER_A_ID, "file_name": "policy.pdf", "file_type": "pdf"},
        {"id": d2, "user_id": USER_A_ID, "file_name": "sales.xlsx", "file_type": "xlsx"},
        {"id": d3, "user_id": USER_A_ID, "file_name": "notes.txt", "file_type": "txt"},
    ]
    db.hits = [
        {"id": "h1", "document_id": d1, "file_name": "policy.pdf", "file_type": "pdf", "content": "PDF fact.", "location_label": "Page 1", "similarity": 0.8},
        {"id": "h2", "document_id": d2, "file_name": "sales.xlsx", "file_type": "xlsx", "content": "Row 2: Customer Name = Rohan | Car Name = Thar", "location_label": "Sheet1, Row 2", "similarity": 0.7},
        {"id": "h3", "document_id": d3, "file_name": "notes.txt", "file_type": "txt", "content": "Secret excluded txt fact.", "location_label": "Document", "similarity": 0.99},
    ]

    seen_prompts = []

    def generate_content(model, contents, config):
        seen_prompts.append(contents)
        return SimpleNamespace(text="Found in policy [S1] and sales [S2].")

    monkeypatch.setattr(ai.models, "generate_content", generate_content)

    # Combine document_ids=[d2] + file_types=['pdf'] -> includes d1 (pdf) and d2 (xlsx), excludes d3 (txt).
    res = client.post(
        "/ask",
        json={"question": "What do the selected files say?", "document_ids": [d2], "file_types": ["pdf"]},
    )

    assert res.status_code == 200
    body = res.json()
    assert {c["file_name"] for c in body["citations"]} == {"policy.pdf", "sales.xlsx"}
    assert "Secret excluded txt fact." not in seen_prompts[0]


def test_ask_returns_not_found_without_calling_llm_when_type_filter_matches_no_docs(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch)
    d1 = "11111111-1111-4111-8111-111111111111"
    db.tables["documents"] = [{"id": d1, "user_id": USER_A_ID, "file_name": "notes.txt", "file_type": "txt"}]
    db.hits = [{"id": "h1", "document_id": d1, "file_name": "notes.txt", "file_type": "txt", "content": "Secret txt.", "location_label": "Document", "similarity": 0.9}]

    def fail_if_called(*_a, **_kw):
        raise AssertionError("LLM should not be called when filter excludes all docs")

    monkeypatch.setattr(ai.models, "generate_content", fail_if_called)

    res = client.post(
        "/ask",
        json={"question": "What is in the PDF?", "file_types": ["pdf"]},
    )

    assert res.status_code == 200
    assert res.json()["citations"] == []
    assert "couldn't find" in res.json()["answer"].lower()


def test_ask_returns_only_relevant_row_with_structured_fields_and_grouped_duplicates(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch)
    d1 = "11111111-1111-4111-8111-111111111111"
    db.tables["documents"] = [{"id": d1, "user_id": USER_A_ID, "file_name": "Car_Sales.xlsx", "file_type": "xlsx"}]
    chunk_text = (
        "Row 7: Customer Name = Sana Khan | Customer Phone = 9461717870 | Car Name = Mahindra Thar\n"
        "Row 8: Customer Name = Kiara Iyer | Customer Phone = 9647139716 | Car Name = Maruti Swift\n"
        "Row 11: Customer Name = Sana Khan | Customer Phone = 9320718914 | Car Name = Mahindra Thar"
    )
    db.tables["document_chunks"] = [
        {"id": "c1", "document_id": d1, "content": chunk_text, "location_label": "Car Sales, Rows 7-11", "metadata": {"sheet_name": "Car Sales"}}
    ]
    db.hits = [
        {"id": "c1", "document_id": d1, "file_name": "Car_Sales.xlsx", "file_type": "xlsx", "content": chunk_text, "location_label": "Car Sales, Rows 7-11", "similarity": 0.75}
    ]
    ai.reply_text = "Sana Khan (1) [S1] and Sana Khan (2) [S2] bought the Mahindra Thar."

    res = client.post(
        "/ask",
        json={"question": "Who bought a Mahindra Thar?", "document_ids": [d1]},
    )

    assert res.status_code == 200
    cits = res.json()["citations"]
    assert len(cits) == 2
    assert [c["row_number"] for c in cits] == [7, 11]
    assert [c["customer_label"] for c in cits] == ["Sana Khan (1)", "Sana Khan (2)"]
    assert all("Kiara Iyer" not in c["content"] for c in cits)
    assert all("9461717870" not in c["content"] and "9320718914" not in c["content"] for c in cits)


def test_ingest_stores_chunks_in_supabase_when_embedding_quota_hit(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch)
    signed = client.post("/uploads/sign", json={"file_name": "policy.txt"}).json()
    db.files[signed["path"]] = b"Employees get 25 days of annual leave and a $500 travel stipend."

    def quota_error(*_args, **_kwargs):
        raise RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 42.5s.")

    monkeypatch.setattr(ai.models, "embed_content", quota_error)

    res = client.post("/ingest", json={"file_name": "policy.txt", "storage_path": signed["path"]})

    assert res.status_code == 200
    body = res.json()
    assert body["embeddings_ready"] is False
    assert body["chunks_ingested"] == 1
    assert len(db.tables["document_chunks"]) == 1
    assert db.tables["document_chunks"][0]["metadata"]["embedded"] is False

    # Question answering still retrieves from Supabase chunks and generates grounded citations even if embed quota is hit.
    ai.reply_text = "Employees get 25 days of annual leave [S1]."
    ask_res = client.post(
        "/ask",
        json={"question": "How many days of annual leave do employees get?"},
    )
    assert ask_res.status_code == 200
    assert "25 days" in ask_res.json()["answer"]
    assert len(ask_res.json()["citations"]) == 1
    assert ask_res.json()["citations"][0]["file_name"] == "policy.txt"


def test_large_upload_skips_upload_embedding_and_supports_summary_query(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch)
    signed = client.post("/uploads/sign", json={"file_name": "manual.txt"}).json()
    # 55 separate sections > EAGER_EMBED_LIMIT (45) so upload stores directly in Supabase with 0 embed calls.
    sections = []
    for i in range(55):
        sections.append(f"Section {i + 1}: Compliance rule {i + 1} applies in quarter {(i % 4) + 1} with budget ${(i + 1) * 100}. " + ("detail " * 230))
    db.files[signed["path"]] = "\n\n".join(sections).encode("utf-8")

    res = client.post("/ingest", json={"file_name": "manual.txt", "storage_path": signed["path"]})

    assert res.status_code == 200
    body = res.json()
    assert body["chunks_ingested"] > 45
    assert body["embeddings_ready"] is False
    assert ai.embed_calls == 0

    ai.reply_text = "Key compliance rules cover quarters 1 through 4 [S1]."
    summary_res = client.post("/ask", json={"question": "Summarize key points"})
    assert summary_res.status_code == 200
    assert len(summary_res.json()["citations"]) >= 1


def test_large_spreadsheet_aggregation_evaluates_over_100_rows(monkeypatch):
    db, ai, client = setup_fakes(monkeypatch)
    d1 = "11111111-1111-4111-8111-111111111111"
    db.tables["documents"] = [{"id": d1, "user_id": USER_A_ID, "file_name": "big_salon.xlsx", "file_type": "xlsx"}]
    rows = [
        f"Row {i}: Customer Name = Customer {i} | Amount = {500 if i % 20 == 0 else 2000} | Date = 2026-11-{(i % 28) + 1:02d}"
        for i in range(2, 122)
    ]
    for idx in range(0, len(rows), 10):
        db.tables["document_chunks"].append(
            {
                "id": f"chunk-{idx}",
                "document_id": d1,
                "content": "\n".join(rows[idx : idx + 10]),
                "location_label": f"Sheet1, Rows {idx + 2}-{idx + 11}",
                "metadata": {"embedded": True},
            }
        )

    seen_prompts = []

    def generate_content(model, contents, config):
        seen_prompts.append(contents)
        return SimpleNamespace(text="6 customers paid < 1000 [S19].")

    monkeypatch.setattr(ai.models, "generate_content", generate_content)

    res = client.post("/ask", json={"question": "How many customers paid < 1000 in November?", "document_ids": [d1]})
    assert res.status_code == 200
    assert "Row 121:" in seen_prompts[0]
    assert "Row 20:" in seen_prompts[0]
