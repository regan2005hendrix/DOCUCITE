"""Row-level tabular parsing, relevance filtering, and duplicate person disambiguation."""
from __future__ import annotations

import re
from collections import defaultdict

ROW_LINE_RE = re.compile(r"^Row\s+(\d+):\s*(.+)$")
TABULAR_TYPES = {"xlsx", "xls", "csv"}

STOPWORDS = {
    "a", "about", "all", "an", "and", "any", "are", "as", "at", "be", "bought", "buy",
    "by", "car", "cars", "client", "clients", "customer", "customers", "data", "detail",
    "details", "did", "do", "document", "documents", "each", "entries", "entry", "excel",
    "file", "files", "find", "for", "from", "get", "give", "has", "have", "her", "his",
    "how", "in", "info", "information", "is", "it", "list", "many", "me", "much", "my",
    "name", "names", "of", "on", "or", "please", "purchase", "purchased", "purchases",
    "record", "records", "row", "rows", "sale", "sales", "sheet", "show", "sold", "table",
    "tell", "that", "the", "their", "them", "these", "this", "those", "to", "vehicle",
    "vehicles", "was", "were", "what", "when", "where", "which", "who", "whom", "with",
}

NAME_FIELD_KEYS = {
    "customer name", "client name", "buyer name", "full name", "person name",
    "employee name", "customer", "client", "buyer", "name",
}
STRONG_ID_KEYS = {
    "customer id", "client id", "user id", "member id", "account id", "id",
    "email", "email address", "e-mail", "pan", "ssn", "aadhaar",
}
PHONE_FIELD_KEYS = {
    "customer phone", "phone", "phone number", "mobile", "mobile number",
    "contact", "contact number", "telephone", "tel",
}
EMPTY_PLACEHOLDERS = {"", "n/a", "na", "none", "null", "-", "--"}


def is_phone_query(question: str) -> bool:
    return bool(re.search(r"\b(phone|mobile|cell|telephone|contact\s*(?:no|number)|call)\b", question, re.IGNORECASE))


def extract_query_tokens(question: str) -> list[str]:
    cleaned = re.sub(r"['’]s\b", "", question.lower())
    raw_tokens = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", cleaned)
    tokens: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        if len(tok) < 2 or tok in STOPWORDS or tok in seen:
            continue
        seen.add(tok)
        tokens.append(tok)
    return tokens


def _parse_row_fields(line: str) -> tuple[int | None, list[tuple[str, str]]]:
    match = ROW_LINE_RE.match(line.strip())
    if not match:
        return None, []
    row_number = int(match.group(1))
    body = match.group(2)
    fields: list[tuple[str, str]] = []
    for part in body.split(" | "):
        if "=" not in part:
            continue
        label, value = part.split("=", 1)
        label = label.strip()
        value = value.strip()
        if label:
            fields.append((label, value))
    return row_number, fields


def _sheet_from_location(location_label: str) -> str | None:
    if ", Row" in location_label:
        return location_label.split(", Row", 1)[0].strip() or None
    return None


def _is_phone_label(label: str) -> bool:
    norm = label.strip().lower()
    return norm in PHONE_FIELD_KEYS or "phone" in norm or "mobile" in norm


def _is_name_label(label: str) -> bool:
    return label.strip().lower() in NAME_FIELD_KEYS


def _is_identity_label(label: str) -> bool:
    norm = label.strip().lower()
    return norm in STRONG_ID_KEYS or _is_phone_label(label) or "email" in norm


def _normalize_id_value(label: str, value: str) -> str:
    val = value.strip().lower()
    if val in EMPTY_PLACEHOLDERS:
        return ""
    if _is_phone_label(label):
        digits = re.sub(r"\D", "", val)
        return digits or val
    return val


def _score_row(fields: list[tuple[str, str]], tokens: list[str], include_phone: bool) -> int:
    if not tokens:
        return 0
    searchable_parts = []
    for label, value in fields:
        if _is_phone_label(label) and not include_phone and not any(t.isdigit() for t in tokens):
            continue
        searchable_parts.append(value.lower())
    value_text = " | ".join(searchable_parts)
    score = 0
    for tok in tokens:
        if re.search(rf"\b{re.escape(tok)}\b", value_text) or (len(tok) >= 4 and tok in value_text):
            score += 1
    return score


def _split_tabular_hit(hit: dict) -> list[dict]:
    content = hit.get("content") or ""
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    if not lines:
        return []
    sheet_name = _sheet_from_location(hit.get("location_label", ""))
    expanded = []
    for line in lines:
        row_number, fields = _parse_row_fields(line)
        if row_number is None or not fields:
            continue
        loc = f"{sheet_name}, Row {row_number}" if sheet_name else f"Row {row_number}"
        expanded.append(
            {
                "document_id": hit.get("document_id", ""),
                "file_name": hit.get("file_name", ""),
                "file_type": hit.get("file_type", ""),
                "location_label": loc,
                "sheet_name": sheet_name,
                "row_number": row_number,
                "fields": fields,
                "raw_line": line,
            }
        )
    return expanded


def _disambiguate_rows(rows: list[dict], include_phone: bool) -> list[dict]:
    # Identify distinct people sharing the same customer name using secondary identity fields.
    signatures_by_name: dict[str, list[str]] = defaultdict(list)

    for row in rows:
        name_val = ""
        id_parts: list[str] = []
        for label, value in row["fields"]:
            if _is_name_label(label) and not name_val:
                name_val = value.strip()
            elif _is_identity_label(label):
                norm_id = _normalize_id_value(label, value)
                if norm_id:
                    id_parts.append(f"{label.strip().lower()}={norm_id}")
        row["_name_val"] = name_val
        name_norm = name_val.lower()
        row["_name_norm"] = name_norm
        if not name_norm:
            row["_identity_sig"] = ""
            continue
        if id_parts:
            sig = "|".join(sorted(id_parts))
        else:
            # Never merge identical names across rows when no secondary identity exists.
            sig = f"row:{row['document_id']}:{row['sheet_name'] or ''}:{row['row_number']}"
        row["_identity_sig"] = sig
        if sig not in signatures_by_name[name_norm]:
            signatures_by_name[name_norm].append(sig)

    out: list[dict] = []
    for index, row in enumerate(rows, 1):
        name_val = row["_name_val"]
        name_norm = row["_name_norm"]
        sig = row["_identity_sig"]
        sigs = signatures_by_name.get(name_norm, [])

        if name_val and len(sigs) > 1:
            person_idx = sigs.index(sig) + 1
            customer_label = f"{name_val} ({person_idx})"
            group_key = f"{name_norm}::{person_idx}"
        elif name_val:
            customer_label = name_val
            group_key = f"{name_norm}::1"
        else:
            customer_label = None
            group_key = f"doc:{row['document_id']}:{row['sheet_name'] or ''}"

        visible_fields: list[dict[str, str]] = []
        prompt_parts: list[str] = []
        for label, value in row["fields"]:
            if _is_phone_label(label) and not include_phone:
                continue
            if _is_name_label(label) and customer_label:
                prompt_parts.append(f"{label} = {customer_label}")
                continue
            prompt_parts.append(f"{label} = {value}")
            visible_fields.append({"label": label, "value": value})

        formatted_content = f"Row {row['row_number']}: " + " | ".join(prompt_parts)
        out.append(
            {
                "key": f"S{index}",
                "document_id": row["document_id"],
                "file_name": row["file_name"],
                "file_type": row["file_type"],
                "location_label": row["location_label"],
                "sheet_name": row["sheet_name"],
                "row_number": row["row_number"],
                "customer_label": customer_label,
                "group_key": group_key,
                "fields": visible_fields,
                "content": formatted_content,
            }
        )
    return out


AGGREGATION_OR_COMPARISON_RE = re.compile(
    r"(?:\b(?:how many|count|number of|total|average|avg|sum|summary|summarize|less than|greater than|more than|under|below|above|least|most|highest|lowest|min|minimum|max|maximum|between|equal(?:s| to)?|at least|at most|no more than|no less than|who paid|which user|which customer|which people|all customer|list all|show all|whole month|this month|last month|starting of|till the end|january|february|march|april|may|june|july|august|september|october|november|december)\b|(?:<=|>=|<|>)\s*\d)",
    re.IGNORECASE,
)

AGGREGATION_NOISE_WORDS = {
    "above", "amount", "apr", "april", "aug", "august", "average", "avg", "below",
    "between", "bought", "cost", "count", "date", "dates", "dec", "december", "end",
    "equal", "equals", "feb", "february", "figure", "figures", "greater", "highest",
    "how", "inr", "item", "items", "jan", "january", "jul", "july", "jun", "june",
    "last", "least", "less", "lowest", "many", "mar", "march", "max", "maximum",
    "may", "min", "minimum", "month", "months", "more", "most", "nov", "november",
    "number", "oct", "october", "out", "paid", "pay", "paying", "people", "person",
    "price", "product", "products", "purchase", "purchased", "purchases", "qty",
    "quantity", "rs", "rupee", "rupees", "rupess", "sep", "september", "service",
    "services", "sold", "starting", "sum", "summarize", "summary", "than", "till",
    "total", "under", "until", "user", "users", "value", "whole",
}


def is_aggregation_or_comparison_query(question: str) -> bool:
    return bool(AGGREGATION_OR_COMPARISON_RE.search(question))


def extract_entity_tokens(question: str) -> list[str]:
    return [
        tok
        for tok in extract_query_tokens(question)
        if not tok.isdigit() and tok not in AGGREGATION_NOISE_WORDS
    ]


def _is_summary_row(row: dict) -> bool:
    return any(
        val.strip().lower() in {"total", "grand total", "subtotal", "sub total"}
        for _, val in row.get("fields", [])[:2]
    )


def _interleave_by_sheet(rows: list[dict]) -> list[dict]:
    """Keep summary/total rows first, then interleave rows fairly across files/sheets."""
    summary_rows = [r for r in rows if _is_summary_row(r)]
    other_rows = [r for r in rows if not _is_summary_row(r)]
    buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in other_rows:
        buckets[(str(r["file_name"]), r["sheet_name"] or "")].append(r)
    ordered_buckets = [buckets[k] for k in sorted(buckets.keys())]
    interleaved: list[dict] = list(summary_rows)
    idx = 0
    while True:
        added = False
        for b in ordered_buckets:
            if idx < len(b):
                interleaved.append(b[idx])
                added = True
        if not added:
            break
        idx += 1
    return interleaved
def prepare_sources(
    question: str,
    hits: list[dict],
    max_tabular: int = 40,
    max_prompt_chars: int = 110_000,
) -> list[dict]:
    """Expand tabular chunks into exact matching rows and disambiguate duplicate names."""
    include_phone = is_phone_query(question)
    tokens = extract_query_tokens(question)
    is_agg = is_aggregation_or_comparison_query(question)

    tabular_rows: list[dict] = []
    prose_hits: list[dict] = []
    seen_row_keys: set[tuple] = set()
    seen_prose_keys: set[tuple] = set()

    for hit in hits:
        is_tabular = hit.get("file_type") in TABULAR_TYPES or any(
            ROW_LINE_RE.match(line.strip()) for line in (hit.get("content") or "").splitlines()
        )
        if is_tabular:
            expanded = _split_tabular_hit(hit)
            if expanded:
                for row in expanded:
                    rk = (row["document_id"], row["sheet_name"] or "", row["row_number"])
                    if rk not in seen_row_keys:
                        seen_row_keys.add(rk)
                        tabular_rows.append(row)
                continue
        pk = (hit.get("document_id", ""), hit.get("location_label", ""), hit.get("content", ""))
        if pk not in seen_prose_keys:
            seen_prose_keys.add(pk)
            prose_hits.append(hit)

    if tabular_rows:
        if not is_agg:
            scored = [(_score_row(r["fields"], tokens, include_phone), r) for r in tabular_rows]
            max_score = max((score for score, _ in scored), default=0)
            if max_score >= 2:
                tabular_rows = [r for score, r in scored if score == max_score]
            elif max_score == 1:
                matching = [r for score, r in scored if score >= 1]
                if matching:
                    tabular_rows = matching
        elif len(tabular_rows) > max_tabular:
            entity_tokens = extract_entity_tokens(question)
            if entity_tokens:
                scored = [(_score_row(r["fields"], entity_tokens, include_phone), r) for r in tabular_rows]
                max_score = max((score for score, _ in scored), default=0)
                if max_score >= 2:
                    tabular_rows = [r for score, r in scored if score == max_score]
                elif max_score == 1:
                    matching = [r for score, r in scored if score >= 1]
                    if matching:
                        tabular_rows = matching
        tabular_rows.sort(key=lambda r: (str(r["file_name"]), r["sheet_name"] or "", r["row_number"]))
        if is_agg:
            tabular_rows = _interleave_by_sheet(tabular_rows)
        effective_max = max(max_tabular, 500) if is_agg else max_tabular
        bounded_rows: list[dict] = []
        total_chars = 0
        for row in tabular_rows[:effective_max]:
            row_cost = len(row.get("raw_line", "")) + 60
            if bounded_rows and total_chars + row_cost > max_prompt_chars:
                break
            bounded_rows.append(row)
            total_chars += row_cost
        bounded_rows.sort(key=lambda r: (str(r["file_name"]), r["sheet_name"] or "", r["row_number"]))
        tabular_rows = bounded_rows

    disambiguated_rows = _disambiguate_rows(tabular_rows, include_phone) if tabular_rows else []

    sources: list[dict] = []
    for item in disambiguated_rows:
        item["key"] = f"S{len(sources) + 1}"
        sources.append(item)

    for hit in prose_hits:
        sources.append(
            {
                "key": f"S{len(sources) + 1}",
                "document_id": hit.get("document_id", ""),
                "file_name": hit.get("file_name", ""),
                "file_type": hit.get("file_type", ""),
                "location_label": hit.get("location_label", ""),
                "sheet_name": None,
                "row_number": None,
                "customer_label": None,
                "group_key": f"doc:{hit.get('document_id', hit.get('file_name', ''))}",
                "fields": [],
                "content": hit.get("content", ""),
            }
        )
    return sources
