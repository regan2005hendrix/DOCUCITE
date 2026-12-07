# SECURITY.md — Protected Files, Data & Change Policy

> **Mandatory Rule for AI Agents & Contributors:**
> Do **not** modify, delete, expose, bypass, or weaken any of the protected files, secrets, database policies, or security controls listed below **without explicit permission from the project owner (`Regan Hendriques`)**.

---

## 1. Protected Files & Secrets (Never Touch or Expose)

| Asset | Location / Scope | Protection Rule |
| --- | --- | --- |
| **Environment Secrets** | `backend/.env`, `frontend/.env`, Vercel Env Vars | **Never commit, print, log, or expose** `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`, `DOCUCITE_ACCESS_TOKEN`, or `DOCUCITE_PASSWORD`. Never place server secrets in `VITE_*` variables. |
| **Ignore Rules** | `.gitignore`, `.vercelignore` | **Never remove** `.env`, `backend/.venv/`, `frontend/node_modules/`, `frontend/dist/`, or `.vercel/` from ignore rules. |
| **Database Schema & RLS** | `backend/schema.sql` | **Owner approval required** before altering `user_id` foreign keys, disabling Row-Level Security (`RLS`), changing `revoke all ... from anon, authenticated`, or modifying `match_documents` `filter_user_id` scoping. |
| **Deployment Config** | `vercel.json`, `.vercel/project.json` | **Owner approval required** before changing production routing, service bindings, or Vercel project/team links. |

---

## 2. Critical Security & Privacy Controls (Do Not Weaken)

1. **Authentication (`backend/main.py` — `require_auth`):**
   - Every endpoint except `GET /health` must require `Depends(require_auth)` verifying the user's Supabase JWT via `db.auth.get_user(token)`.
   - Never revert endpoints to unauthenticated/public access or hardcode bypass tokens.
2. **Per-User Data Isolation (`backend/main.py` & `backend/schema.sql`):**
   - Every query to `documents`, `document_chunks`, `chats`, and `match_documents` must remain strictly scoped to the authenticated `user_id`.
   - Storage upload paths must remain validated against `STORAGE_PATH_RE` and `match.group(1) == user_id` (`uploads/{user_id}/{uuid}/file.{ext}`).
3. **Production User Data (Supabase DB & Storage):**
   - Never delete, truncate, migrate, or inspect live user documents, chunks, `chats`, or `auth.users` records without explicit owner instruction.
4. **Phone Privacy & Grounding Guards (`backend/records.py` & `backend/main.py`):**
   - Phone numbers must remain redacted from prompts and UI citation cards unless `is_phone_query(question)` is True.
   - Strict `[S#]` citation validation (`NOT_FOUND_ANSWER` / `UNVERIFIED_ANSWER`) must not be relaxed to allow uncited factual claims.
5. **Upload & Input Validation:**
   - Keep `MAX_BYTES = 20 MB`, `MAX_CHUNKS = 3000`, `SUPPORTED` extension allowlist, and `STORAGE_PATH_RE` path-traversal checks intact.

---

## 3. Agent Efficiency & Safety Workflow

- **Read `AGENTS.md` first** to locate the exact file/function before opening code files.
- **Do not touch unrelated files** or refactor security/auth boundaries while working on UI or feature requests.
- **Always run tests** (`pytest backend/tests` and `npm --prefix frontend test -- --run`) after any authorized code edit before deploying.
