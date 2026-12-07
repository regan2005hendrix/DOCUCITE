# DocuCite — Multi-User Grounded RAG Workspace

DocuCite is a full-stack, multi-user Retrieval-Augmented Generation (RAG) web application that lets users upload PDF, Excel, CSV, Word, TXT, and Markdown documents and ask natural-language questions with **exact, clickable row-level and excerpt citations**.

Live deployment: **[https://docucite-rag.vercel.app](https://docucite-rag.vercel.app)**

---

## Architecture & Tech Stack

| Layer | Technology | Purpose |
| --- | --- | --- |
| **Frontend** | React + Vite (`frontend/`) | Responsive chat workspace, per-chat document/type scope picker, citation cards, Light & high-contrast B&W themes |
| **Backend API** | FastAPI + Python 3.12 (`backend/`) | JWT verification, multi-format parsing, hybrid retrieval, row disambiguation, grounded citation validation |
| **Database & Vector Store** | Supabase Postgres + `pgvector` (HNSW) | Per-user `documents`, `document_chunks` (768-dim cosine vectors), `chats`, and `match_documents` RPC |
| **File Storage & Auth** | Supabase Storage + Supabase Auth | Private signed uploads (`uploads/{user_id}/...`), Email/Password & Google OAuth |
| **AI Models** | Google Gen AI (`google-genai`) | `gemini-embedding-001` (768-dim) for embeddings; `gemini-3-flash-preview` with automatic model fallback for answers |
| **Hosting** | Vercel Services (`vercel.json`) | Serves Vite SPA frontend and Python FastAPI backend under `/api/*` |

---

## What We Built & Solved for the RAG Pipeline

### 1. Multi-User Authentication & Strict Data Isolation
- **Supabase Auth (Email/Password + Google OAuth):** Users sign up or sign in via Email/Password or **Continue with Google** (automatically shown when enabled in Supabase Auth settings).
- **JWT-Protected API:** Every backend endpoint except `GET /health` verifies the caller's Supabase JWT via `db.auth.get_user(token)` and extracts `user_id`.
- **Isolated Storage & Database:**
  - Uploaded files are stored under user-namespaced keys (`uploads/{user_id}/{uuid}/file.{ext}`).
  - `public.documents` and `public.chats` filter every read, query, update, and delete by `user_id`, with Row-Level Security (RLS) enabled.
  - New users always start with an empty Library (`0 files`) and a fresh chat—never seeing legacy, dummy, or other users' documents.
  - Persistent `public.chats` table saves each user's conversations, selected document filters, and citations across hard refreshes and devices.

### 2. Quota-Resilient Hybrid Ingestion (`backend/parsers.py` & `backend/main.py`)
- **Direct-to-Storage Uploads:** The browser requests a short-lived signed upload URL (`POST /uploads/sign`), uploads directly to the private Supabase `documents` bucket (up to 20 MB), and triggers `POST /ingest`.
- **Format-Specific Parsing:**
  - **Spreadsheets & CSV (`.xlsx`, `.xls`, `.csv`):** Converts rows into structured `Row <N>: Col = Val | ...` lines with sheet metadata, ignoring trailing blank rows and decoding Windows-1252 CSVs cleanly.
  - **Documents (`.pdf`, `.docx`, `.txt`, `.md`):** Extracts Word paragraphs + tables, Markdown sections (ignoring `#` comments inside code fences), and PDFs using a **Hybrid Format-Aware + Gemini Vision fallback** (`pypdf` for clean text PDFs, automatic Gemini Vision OCR for scanned/image PDFs up to 25 pages). Password-protected PDFs are rejected with clear error messages.
- **Deferred Embeddings Fallback:** Files up to `45` chunks (`EAGER_EMBED_LIMIT`) are eagerly embedded with normalized 768-d `gemini-embedding-001` vectors. Larger files (up to `3,000` chunks) or free-tier `429` quota hits store chunks with `embedded: false` and seamlessly fall back to lexical + on-demand semantic retrieval at query time.

### 3. Accurate Tabular RAG, Aggregations & Wide-Sheet Optimization (`backend/records.py`)
- **Row-Level Expansion & Exact Citations:** Multi-row chunks are split back into individual rows (`[S1]`, `[S2]`, ...), so the UI displays only the exact rows used to answer a question rather than dumping an entire sheet.
- **Duplicate Name Disambiguation & Phone Privacy:**
  - Customers sharing the same name are differentiated using secondary identity fields (phone, email, or ID) into distinct labels such as `Jonathan (1)` and `Jonathan (2)`, while multiple rows for the *same* person are grouped under one heading.
  - Phone numbers are automatically redacted from prompts and UI cards unless the user explicitly asks for a phone number.
- **Analytical, Comparison & Date-Range Queries:**
  - Standard RAG keyword pruning can accidentally drop valid rows on questions like *"how many customers paid < 1000 in November"* (where `"1000"` only matches `Amount = 1000` literally and `"November"` doesn't match ISO `2026-11-01`).
  - `is_aggregation_or_comparison_query()` detects count, sum, average, range, month, and symbolic (`<`, `>`, `<=`, `>=`) queries and preserves all candidate rows instead of pruning on literal thresholds.
- **Wide-Spreadsheet Entity Pre-Filtering & Prompt Budget Guard:**
  - On large/wide sheets (e.g., 1,000+ rows with 40 columns), `extract_entity_tokens()` separates brand/entity terms (like `"Godrej"`) from aggregation noise words (`"how many"`, `"purchased"`, `"items"`), shrinking prompts by >90% (from ~486 KB down to ~25 KB) and enforcing a `110,000`-character budget so requests never time out.

### 4. Grounded Answer Verification & Unambiguous Vector RPC
- **Strict Citation Enforcement:** Answers must cite valid `[S#]` keys from the retrieved sources. Grouped citations like `[S1, S2]` are normalized to `[S1][S2]`, and ungrounded factual replies or hallucinated citation keys are rejected.
- **Unambiguous `match_documents` Calls:** `_vector_hits` always passes all 7 named RPC parameters (including `filter_user_id`) with safe fallback handling, preventing Postgres `PGRST203` function-overload ambiguity errors.

### 5. Frontend Workspace & High-Contrast B&W Theme (`frontend/src/`)
- **Multi-Chat & Scope Filtering:** Create isolated chats (`+ New chat`), clear active history with confirmation, filter by specific documents or file types (`PDF`, `Excel`, `CSV`, `Word`, `TXT`, `Markdown`), and jump directly from inline `[S#]` pills to source cards.
- **Light & Black-and-White High-Contrast Mode:** Instant theme toggle (`B&W Mode` / `Light`) persisted in `localStorage`.

---

## Repository Structure

```text
RAG/
├── backend/
│   ├── main.py              # FastAPI app, Supabase Auth JWT guard, /ingest, /ask, /chats, /documents
│   ├── parsers.py           # PDF, XLSX/XLS, CSV, DOCX, TXT, MD parsers and chunking
│   ├── records.py           # Row expansion, duplicate disambiguation, aggregation & entity filtering
│   ├── schema.sql           # Postgres tables (documents, document_chunks, chats), RLS & match_documents RPC
│   ├── requirements.txt     # Python dependencies
│   └── tests/               # Pytest suite (36 tests: API, auth isolation, parsers, records)
├── frontend/
│   ├── src/
│   │   ├── App.jsx          # Auth UI, chat workspace, scope picker, upload flow, citation rendering
│   │   ├── chats.js         # Chat state & citation grouping helpers
│   │   ├── citations.js     # Inline [S#] citation parser
│   │   └── styles.css       # Light + Black & White high-contrast responsive styles
│   └── package.json         # React 19, Vite, Lucide icons, Supabase JS client
└── vercel.json              # Multi-service Vercel routing (frontend + FastAPI backend)
```

---

## API Reference

All endpoints except `GET /health` require `Authorization: Bearer <supabase_access_token>`.

| Method & Path | Purpose |
| --- | --- |
| `GET /health` | Health check |
| `POST /uploads/sign` | Generate a signed Supabase Storage upload URL under `uploads/{user_id}/...` |
| `POST /ingest` | Download, parse, chunk, embed (or defer), and index an uploaded document |
| `GET /documents` | List documents owned by the authenticated user |
| `DELETE /documents/{id}` | Delete a user-owned document, its chunks, and its storage object |
| `GET /chats` | List saved chats for the authenticated user |
| `PUT /chats/{id}` | Create or update a user-owned chat session |
| `DELETE /chats/{id}` | Delete a user-owned chat session |
| `POST /ask` | Run scoped hybrid retrieval + grounded Gemini QA with inline `[S#]` citations |

---

## Local Setup & Deployment

1. **Supabase Setup:**
   - Create a Supabase project and run [`backend/schema.sql`](backend/schema.sql) in the **SQL Editor**.
   - Create a **private** Storage bucket named `documents` (20 MB limit).
   - Enable Email/Password (and optionally Google OAuth) under **Authentication → Providers**, and add your frontend URLs under **Authentication → URL Configuration**.
2. **Backend:**
   - Copy `backend/.env.example` to `backend/.env` and set `GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `FRONTEND_ORIGIN`, `SUPABASE_STORAGE_BUCKET`, and `GEMINI_CHAT_MODEL`.
   - Create a virtual environment, install dependencies (`pip install -r backend/requirements.txt`), and start the API:
     ```bash
     uvicorn main:app --reload
     ```
3. **Frontend:**
   - Copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY`.
   - Install and run:
     ```bash
     npm --prefix frontend install
     npm --prefix frontend run dev
     ```
4. **Tests:**
   - Backend (`36` tests): `pytest backend/tests -v`
   - Frontend (`6` tests): `npm --prefix frontend test -- --run`
5. **Deploy to Vercel:**
   - Configure the same environment variables in Vercel and run `npx vercel --prod --yes`.
