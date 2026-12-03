create extension if not exists vector;
create table if not exists public.documents (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users(id) on delete cascade,
  file_name text not null,
  file_type text not null check (file_type in ('pdf','xlsx','xls','csv','docx','txt','md')),
  storage_path text not null unique,
  created_at timestamptz not null default now()
);
alter table public.documents add column if not exists user_id uuid references auth.users(id) on delete cascade;
create index if not exists documents_user_id_idx on public.documents(user_id);

create table if not exists public.document_chunks (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references public.documents(id) on delete cascade,
  content text not null,
  location_label text not null,
  metadata jsonb not null default '{}'::jsonb,
  embedding vector(768) not null,
  created_at timestamptz not null default now()
);
create index if not exists document_chunks_document_id_idx on public.document_chunks(document_id);
create index if not exists document_chunks_embedding_hnsw_idx on public.document_chunks using hnsw (embedding vector_cosine_ops);

create table if not exists public.chats (
  id uuid primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null default 'New chat',
  messages jsonb not null default '[]'::jsonb,
  document_ids uuid[] not null default '{}',
  file_types text[] not null default '{}',
  updated_at timestamptz not null default now()
);
create index if not exists chats_user_id_updated_idx on public.chats(user_id, updated_at desc);

drop function if exists public.match_documents(vector, double precision, integer, uuid);
drop function if exists public.match_documents(vector, double precision, integer, uuid, uuid[], text[]);
create or replace function public.match_documents(
  query_embedding vector(768), match_threshold double precision default 0.3,
  match_count integer default 8, filter_document_id uuid default null,
  filter_document_ids uuid[] default null, filter_file_types text[] default null,
  filter_user_id uuid default null
) returns table(id uuid, document_id uuid, file_name text, file_type text, content text, location_label text, similarity double precision)
language plpgsql stable set search_path = public as $$
begin
  -- Enable HNSW iterative scans on pgvector >= 0.8.0 so selective document filters don't miss rows.
  begin
    perform set_config('hnsw.iterative_scan', 'relaxed_order', true);
  exception when undefined_object then
    null;
  end;
  return query
  select c.id, c.document_id, d.file_name, d.file_type, c.content, c.location_label,
         (1 - (c.embedding <=> query_embedding))::double precision
  from public.document_chunks c join public.documents d on d.id = c.document_id
  where (filter_user_id is null or d.user_id = filter_user_id)
    and (
    (
      filter_document_id is null
      and (filter_document_ids is null or cardinality(filter_document_ids) = 0)
      and (filter_file_types is null or cardinality(filter_file_types) = 0)
    )
    or (filter_document_id is not null and c.document_id = filter_document_id)
    or (filter_document_ids is not null and cardinality(filter_document_ids) > 0 and c.document_id = any(filter_document_ids))
    or (filter_file_types is not null and cardinality(filter_file_types) > 0 and d.file_type = any(filter_file_types))
  )
    and coalesce((c.metadata->>'embedded')::boolean, true)
    and 1 - (c.embedding <=> query_embedding) >= match_threshold
  order by c.embedding <=> query_embedding
  limit least(greatest(match_count, 1), 20);
end;
$$;
-- Service role access only. The browser never queries these tables directly.
alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;
alter table public.chats enable row level security;
revoke all on public.documents, public.document_chunks, public.chats from anon, authenticated;
revoke all on function public.match_documents(vector, double precision, integer, uuid, uuid[], text[], uuid) from public, anon, authenticated;
grant select, insert, update, delete on public.documents, public.document_chunks, public.chats to service_role;
grant execute on function public.match_documents(vector, double precision, integer, uuid, uuid[], text[], uuid) to service_role;
