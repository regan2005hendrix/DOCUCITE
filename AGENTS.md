# AGENTS.md — DocuCite Project Knowledge Base

> **For AI Agents:** Read this file and `SECURITY.md` first before scanning the codebase. This file documents the full architecture, file map, data flows, and commands so you can locate targets immediately without reading unrelated files.

---

## 1. Project Overview

**DocuCite** is a multi-user, grounded Retrieval-Augmented Generation (RAG) web workspace. Users sign in with Email/Password or Google OAuth (Supabase Auth), upload documents (`.pdf`, `.xlsx`, `.xls`, `.csv`, `.docx`, `.txt`, `.md`), filter which documents or file types are active per chat, and ask questions answered strictly from their own documents with clickable `[S#]` row/excerpt citations.

- **Production URL:** `https://docucite-rag.vercel.app`
- **GitHub Repository:** `https://github.com/regan2005hendrix/DOCUCITE` (`main` branch)
- **Vercel Project:** `docucite-rag` (`loan-readiness` team)
- **Supabase Project Ref:** `zafjdtaedncpspndbqsw`

---

## 2. Tech Stack

- **Frontend:** React 19 + Vite (`frontend/`), `@supabase/supabase-js`, `lucide-react`, plain CSS with Light + Black & White high-contrast (`[data-theme="bw"]`) themes.
- **Backend:** Python 3.12 + FastAPI + Pydantic + Uvicorn (`backend/`).
- **Database & Vector Store:** Supabase Postgres + `pgvector` (HNSW cosine index, 768-dim) + Row-Level Security (`RLS`).
- **Storage & Auth:** Supabase Storage (private `documents` bucket, signed uploads) + Supabase Auth (Email/Password & Google OAuth, verified via JWT `db.auth.get_user`).
- **AI Models (`google-genai`):**
  - Embeddings: `gemini-embedding-001` (`768` dimensions, L2-normalized).
  - Chat Generation: `gemini-3-flash-preview` (with automatic fallback to `gemini-3.5-flash-lite`, `gemini-3.6-flash`, `gemini-3.5-flash` at `temperature=0`).
- **Deployment:** Vercel Services (`vercel.json` routes `/api/(.*)` -> `backend/main.py` and `/(.*)` -> `frontend/dist`).

---

## 3. Repository File Map

```text
RAG/
├── AGENTS.md                 # This file: architecture, file map, invariants, commands
├── SECURITY.md               # Protected files, secrets, auth/RLS rules (owner approval required)
├── README.md                 # Full user & developer documentation
├── vercel.json               # Vercel Services routing (frontend SPA + Python FastAPI /api)
├── .gitignore                # Excludes .env, .venv, node_modules, dist, .vercel, caches
├── .vercelignore             # Excludes local dev/test artifacts from Vercel uploads
├── backend/
│   ├── main.py               # FastAPI app, Supabase JWT auth, /uploads/sign, /ingest, /documents, /chats, /ask
│   ├── parsers.py            # Parsers & chunkers for PDF, XLSX/XLS, CSV, DOCX, TXT, MD
│   ├── records.py            # Tabular row expansion, duplicate name disambiguation, aggregation & entity filtering
│   ├── schema.sql            # Postgres tables (documents, document_chunks, chats), RLS, match_documents RPC
│   ├── requirements.txt      # Backend Python dependencies
│   ├── .env.example          # Backend env var template (never commit backend/.env)
│   └── tests/
│       ├── test_api.py       # API, multi-user isolation, auth, upload, ask, and fallback tests
│       ├── test_parsers.py   # Parser edge-case tests (encoding, blank rows, code fences, chunking)
│       └── test_records.py   # Row filtering, duplicate customer numbering, phone privacy, wide-sheet tests
└── frontend/
    ├── index.html            # HTML entry point & Google Fonts (Manrope, DM Sans)
    ├── package.json          # Frontend deps & `npm test` / `npm run build` scripts
    ├── vite.config.js        # Vite build configuration
    ├── .env.example          # Frontend env var template (never commit frontend/.env)
    ├── public/favicon.svg    # App favicon
    └── src/
        ├── main.jsx          # React root mount
        ├── App.jsx           # Auth UI (Google + Email), sidebar, scope picker, upload, chat, citations, theme toggle
        ├── chats.js          # Pure helpers: createChat, clearChatHistory, removeChat, resolveScopeDocs, groupCitations
        ├── citations.js      # Pure helper: splitCitationParts ([S1][S2] inline link parser)
        ├── styles.css        # Full responsive UI styles + [data-theme="bw"] high-contrast overrides
        ├── chats.test.mjs    # Unit tests for chat state, scope resolution, and citation grouping
        └── citations.test.mjs# Unit tests for inline citation splitting
```

---

## 4. How the System Works (Key Data Flows)

### A. Authentication & Per-User Isolation
1. Frontend checks `supabase.auth.getSession()` / `onAuthStateChange` and fetches `/auth/v1/settings` to auto-show **Continue with Google** only when `external.google === true` on Supabase.
2. Every backend endpoint except `GET /health` uses `require_auth` (`Depends(require_auth)`), verifying `Authorization: Bearer <supabase_access_token>` via `db.auth.get_user(token)` and returning `user_id`.
3. Every DB query (`documents`, `chats`, `match_documents`) filters by `user_id`. Storage uploads are namespaced under `uploads/{user_id}/{uuid}/file.{ext}`.
4. New users start with an empty Library (`0 files`) and a fresh `New chat`; legacy rows with `user_id = NULL` are never visible to any user.

### B. Document Upload & Ingestion (`POST /uploads/sign` -> `POST /ingest`)
1. Browser requests a short-lived signed upload URL from `POST /uploads/sign` and uploads directly to the private Supabase Storage `documents` bucket (max `20 MB`).
2. `POST /ingest` downloads the file, parses it via `parsers.parse_file(file_name, raw, ai=ai)` (max `3,000` chunks; PDFs use fast `pypdf` extraction with automatic **Gemini Vision OCR fallback** for scanned/image PDFs up to `25` pages), and embeds chunks with `gemini-embedding-001` if `len(chunks) <= 45` (`EAGER_EMBED_LIMIT`).
3. If `len(chunks) > 45` or Gemini returns `429` quota exhaustion, chunks are still saved in `document_chunks` with `DEFERRED_EMBEDDING` and `metadata.embedded = false` so lexical/deferred search still works immediately.

### C. Hybrid RAG & Tabular Intelligence (`POST /ask`)
1. `_resolve_scope(db, payload, user_id)` resolves active user documents matching `document_ids` and/or `file_types`.
2. `_vector_hits(...)` embeds the question (`RETRIEVAL_QUERY`) and calls the 7-argument `match_documents` RPC (`filter_document_id`, `filter_document_ids`, `filter_file_types`, `filter_user_id`) unambiguously, with safe fallback if unavailable.
3. `_lexical_and_deferred_hits(...)` runs hybrid keyword/table retrieval:
   - **Tabular files (`.xlsx`, `.xls`, `.csv`):** On aggregation/comparison/summary queries, uses `extract_entity_tokens(question)` to pre-filter matching chunks via `ILIKE` first (e.g., `"godrej"`), falling back to `.limit(500)` chunks for pure numeric/date queries (e.g., `< 1000 in November`).
   - **Prose files:** Scores chunks via `_score_prose_chunk` and falls back to on-demand cosine scoring for `embedded: false` chunks if keyword search finds nothing.
4. `records.prepare_sources(...)` expands multi-row tabular chunks into individual `Row <N>` records, applies `extract_entity_tokens` + `110,000`-char prompt budget guard on wide sheets, disambiguates duplicate names (`Jonathan (1)`, `Jonathan (2)` via phone/email/ID), and strips phone numbers unless `is_phone_query(question)` is True.
5. Gemini generates a plain-text answer citing `[S1][S2]`. `normalize_citations` expands grouped citations (`[S1, S2]` -> `[S1][S2]`) and validates that all cited keys exist; ungrounded factual answers are replaced with `UNVERIFIED_ANSWER`.

---

## 5. Standard Commands

- **Run Backend Tests (36 tests):**
  ```powershell
  & "backend\.venv\Scripts\pytest.exe" backend/tests -v
  ```
- **Run Frontend Tests (6 tests) & Production Build:**
  ```powershell
  npm --prefix frontend test -- --run
  npm --prefix frontend run build
  ```
- **Deploy to Vercel Production:**
  ```powershell
  npx vercel --prod --yes
  ```
