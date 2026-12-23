import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import records


def test_filter_tabular_hits_keeps_only_matching_rows_from_multi_row_chunk():
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "Car_Sales.xlsx",
            "file_type": "xlsx",
            "location_label": "Car Sales, Rows 62-66",
            "content": (
                "Row 62: Customer Name = Rohan Iyer | Customer Phone = 9665858107 | Car Name = Mahindra Thar | Sales Location = Bengaluru\n"
                "Row 63: Customer Name = Rohan Iyer | Customer Phone = 9172208384 | Car Name = Mahindra Scorpio-N | Sales Location = Navi Mumbai\n"
                "Row 64: Customer Name = Kiara Rao | Customer Phone = 9114927171 | Car Name = Tata Nexon | Sales Location = Delhi\n"
                "Row 65: Customer Name = Sana Reddy | Customer Phone = 9330425237 | Car Name = Tata Tiago EV | Sales Location = Chennai"
            ),
        }
    ]

    rows = records.prepare_sources("Show me Rohan's Mahindra Thar car sales details", hits)

    assert len(rows) == 1
    assert rows[0]["row_number"] == 62
    assert "Rohan Iyer" in rows[0]["content"]
    assert "Kiara Rao" not in rows[0]["content"]
    assert "Mahindra Scorpio-N" not in rows[0]["content"]


def test_duplicate_names_with_different_phones_get_numbered_and_hide_phones():
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "Car_Sales.xlsx",
            "file_type": "xlsx",
            "location_label": "Car Sales, Rows 7-11",
            "content": (
                "Row 7: Customer Name = Sana Khan | Customer Phone = 9461717870 | Car Name = Mahindra Thar | Selling Amount (INR) = 780000\n"
                "Row 8: Customer Name = Kiara Iyer | Customer Phone = 9647139716 | Car Name = Maruti Swift | Selling Amount (INR) = 980000\n"
                "Row 11: Customer Name = Sana Khan | Customer Phone = 9320718914 | Car Name = Mahindra Thar | Selling Amount (INR) = 1950000"
            ),
        }
    ]

    sources = records.prepare_sources("Who bought a Mahindra Thar?", hits)

    assert len(sources) == 2
    assert [s["customer_label"] for s in sources] == ["Sana Khan (1)", "Sana Khan (2)"]
    assert sources[0]["group_key"] != sources[1]["group_key"]
    for src in sources:
        assert "9461717870" not in src["content"]
        assert "9320718914" not in src["content"]
        assert all("phone" not in f["label"].lower() for f in src["fields"])


def test_duplicate_names_with_same_phone_group_as_same_person():
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "Car_Sales.xlsx",
            "file_type": "xlsx",
            "location_label": "Car Sales, Row 10",
            "content": "Row 10: Customer Name = Jonathan | Customer Phone = 9876543210 | Car Name = Tata Nexon",
        },
        {
            "id": "c2",
            "document_id": "d1",
            "file_name": "Car_Sales.xlsx",
            "file_type": "xlsx",
            "location_label": "Car Sales, Row 24",
            "content": "Row 24: Customer Name = Jonathan | Customer Phone = 9876543210 | Car Name = Mahindra Thar",
        },
        {
            "id": "c3",
            "document_id": "d1",
            "file_name": "Car_Sales.xlsx",
            "file_type": "xlsx",
            "location_label": "Car Sales, Row 31",
            "content": "Row 31: Customer Name = Jonathan | Customer Phone = 9123456780 | Car Name = Kia Seltos",
        },
    ]

    sources = records.prepare_sources("Show me Jonathan's purchases", hits)

    assert len(sources) == 3
    assert [s["customer_label"] for s in sources] == ["Jonathan (1)", "Jonathan (1)", "Jonathan (2)"]
    assert sources[0]["group_key"] == sources[1]["group_key"]
    assert sources[1]["group_key"] != sources[2]["group_key"]


def test_single_person_with_multiple_rows_has_no_numeric_suffix():
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "Car_Sales.xlsx",
            "file_type": "xlsx",
            "location_label": "Car Sales, Row 10",
            "content": "Row 10: Customer Name = Jonathan | Customer Phone = 9876543210 | Car Name = Tata Nexon",
        },
        {
            "id": "c2",
            "document_id": "d1",
            "file_name": "Car_Sales.xlsx",
            "file_type": "xlsx",
            "location_label": "Car Sales, Row 24",
            "content": "Row 24: Customer Name = Jonathan | Customer Phone = 9876543210 | Car Name = Mahindra Thar",
        },
    ]

    sources = records.prepare_sources("Show me Jonathan's purchases", hits)

    assert [s["customer_label"] for s in sources] == ["Jonathan", "Jonathan"]
    assert sources[0]["group_key"] == sources[1]["group_key"]


def test_same_name_without_secondary_id_is_not_merged():
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "Sales.csv",
            "file_type": "csv",
            "location_label": "Rows 2-3",
            "content": (
                "Row 2: Customer Name = Jonathan | Car Name = Tata Nexon\n"
                "Row 3: Customer Name = Jonathan | Car Name = Kia Sonet"
            ),
        }
    ]

    sources = records.prepare_sources("Show me Jonathan's sales", hits)

    assert [s["customer_label"] for s in sources] == ["Jonathan (1)", "Jonathan (2)"]
    assert sources[0]["group_key"] != sources[1]["group_key"]


def test_phone_kept_when_question_explicitly_asks_for_phone():
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "Car_Sales.xlsx",
            "file_type": "xlsx",
            "location_label": "Car Sales, Row 62",
            "content": "Row 62: Customer Name = Rohan Iyer | Customer Phone = 9665858107 | Car Name = Mahindra Thar",
        }
    ]

    sources = records.prepare_sources("What is Rohan Iyer's phone number?", hits)

    assert len(sources) == 1
    assert "9665858107" in sources[0]["content"]
    assert any(f["value"] == "9665858107" for f in sources[0]["fields"])


def test_aggregation_query_keeps_all_rows_for_numerical_filtering():
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "Salon.xlsx",
            "file_type": "xlsx",
            "location_label": "Salon Records, Rows 2-4",
            "content": (
                "Row 2: Customer Name = Anjali | Amount = 600\n"
                "Row 3: Customer Name = Meera | Amount = 1000\n"
                "Row 4: Customer Name = Sneha | Amount = 1800"
            ),
        }
    ]
    sources = records.prepare_sources("find out how many customer paid for services less than 1000 rupess", hits)
    assert len(sources) == 3
    assert any("600" in s["content"] for s in sources)


def test_symbolic_comparison_and_large_row_count_preserved():
    rows = "\n".join(
        f"Row {i}: Customer Name = Person {i} | Amount = {400 if i == 115 else 1500} | Date = 2026-11-15"
        for i in range(2, 122)
    )
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "Large.xlsx",
            "file_type": "xlsx",
            "location_label": "Sheet1, Rows 2-121",
            "content": rows,
        }
    ]
    sources = records.prepare_sources("customers with amount < 1000 in November", hits)
    assert len(sources) == 120
    assert any(s["row_number"] == 115 and "400" in s["content"] for s in sources)


def test_aggregation_with_entity_token_filters_wide_sheet_under_char_budget():
    wide_padding = " | ".join(f"Col{k} = Value{k}" for k in range(30))
    lines = []
    for i in range(2, 202):
        brand = "Godrej" if i in (5, 42, 188) else "Solo"
        lines.append(f"Row {i}: Product = Item {i} | Brand = {brand} | {wide_padding}")
    hits = [
        {
            "id": "c1",
            "document_id": "d1",
            "file_name": "marketplace_products.xlsx",
            "file_type": "xlsx",
            "location_label": "Products, Rows 2-201",
            "content": "\n".join(lines),
        }
    ]
    sources = records.prepare_sources("find out how many people purchased Godrej items", hits)
    assert len(sources) == 3
    assert [s["row_number"] for s in sources] == [5, 42, 188]


def test_multi_file_aggregation_keeps_total_rows_and_interleaves_fairly():
    pad = " | ".join(f"Day{k} = {k}" for k in range(1, 32))
    dec_rows = [f"Row {i}: Item = DecItem{i} | {pad}" for i in range(2, 62)]
    dec_rows.append(f"Row 62: Item = TOTAL | 14 Dec = 777 | {pad}")
    nov_rows = [f"Row {i}: Item = NovItem{i} | {pad}" for i in range(2, 62)]
    nov_rows.append(f"Row 62: Item = TOTAL | 14 Nov = 963 | {pad}")

    hits = [
        {"id": "c1", "document_id": "d-dec", "file_name": "Dec.xlsx", "file_type": "xlsx", "location_label": "Dec, Rows 2-62", "content": "\n".join(dec_rows)},
        {"id": "c2", "document_id": "d-nov", "file_name": "Nov.xlsx", "file_type": "xlsx", "location_label": "Nov, Rows 2-62", "content": "\n".join(nov_rows)},
    ]
    sources = records.prepare_sources("find out how many Qty sold were on 14 Nov and on 14 Dec", hits, max_prompt_chars=12_000)
    contents = [s["content"] for s in sources]
    assert any("14 Dec = 777" in c for c in contents)
    assert any("14 Nov = 963" in c for c in contents)

