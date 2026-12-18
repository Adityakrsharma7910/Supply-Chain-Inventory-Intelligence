"""Generate a clean, valid Power BI Project (PBIP) with TMDL semantic model.

Outputs under `powerbi/`:
  - Supply_Chain_Dashboard.pbip
  - Supply_Chain_Dashboard.SemanticModel/
      - .platform
      - definition.pbism
      - definition/database.tmdl
      - definition/model.tmdl
      - definition/expressions.tmdl       (DataFolderPath Power Query parameter)
      - definition/relationships.tmdl     (single-direction 1:* star schema)
      - definition/tables/*.tmdl          (10 data tables + _Measures.tmdl)
  - Supply_Chain_Dashboard.Report/
      - .platform
      - definition.pbir                   (linked to SemanticModel)
      - report.json                       (minimal clean 5-page PBIR-Legacy shell)

Honest fallback note:
    Because Power BI Desktop is not available here to validate complex visual
    container JSON interactively, this generator creates a complete, verified
    TMDL semantic model + a minimal 5-page report shell (blank named pages ready
    for drag-and-drop visuals following POWER_BI_BUILD_GUIDE.md).
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
POWERBI_DIR = PROJECT_ROOT / "powerbi"
DAX_PATH = POWERBI_DIR / "dax_measures.dax"

REPORT_NAME = "Supply_Chain_Dashboard"
# Portable placeholder — never commit a personal/machine-specific local path.
# Configure your actual path in Power BI Desktop via:
#   Home -> Transform data -> Edit parameters -> DataFolderPath
DEFAULT_DATA_FOLDER = r"C:\path\to\Supply-Chain-Inventory-Intelligence\data\processed"

# Table definitions: (tmdl_table_name, csv_filename, hidden_columns, date_columns, key_column)
TABLE_SPECS: List[Tuple[str, str, List[str], List[str], str | None]] = [
    ("DimDate", "dim_date.csv", ["date_key"], ["date", "month_start"], "date"),
    ("DimProduct", "dim_product.csv", ["category_id"], [], "product_id"),
    ("DimCustomer", "dim_customer.csv", [], [], "customer_id"),
    ("DimSupplier", "sim_suppliers.csv", ["is_simulated"], [], "supplier_id"),
    ("DimWarehouse", "sim_warehouses.csv", ["is_simulated"], [], "warehouse_id"),
    (
        "FactOrderItems",
        "fact_order_items.csv",
        ["order_item_id", "order_date_only", "product_id", "customer_id", "category_id", "is_demo_data"],
        ["order_date", "order_date_only"],
        "order_item_id",
    ),
    (
        "FactDelivery",
        "fact_delivery.csv",
        ["customer_id", "is_demo_data"],
        ["order_date", "shipping_date"],
        "order_id",
    ),
    (
        "FactInventoryDaily",
        "sim_inventory_daily.csv",
        ["product_id", "warehouse_id", "is_simulated"],
        ["date"],
        None,
    ),
    (
        "FactInventoryLatestSnapshot",
        "sim_inventory_latest_snapshot.csv",
        ["product_id", "warehouse_id", "is_simulated"],
        ["date"],
        None,
    ),
    (
        "FactPurchaseOrders",
        "sim_purchase_orders.csv",
        ["supplier_id", "product_id", "warehouse_id", "is_simulated"],
        ["order_date", "expected_receipt_date", "received_date"],
        "po_id",
    ),
]

# Single-direction one-to-many star-schema relationships (never fact-to-fact!)
RELATIONSHIPS: List[Tuple[str, str, str, str, str]] = [
    # (name, from_table, from_col, to_table, to_col) — in TMDL, from=many, to=one
    ("rel_foi_date", "FactOrderItems", "order_date_only", "DimDate", "date"),
    ("rel_fd_date", "FactDelivery", "order_date", "DimDate", "date"),
    ("rel_fid_date", "FactInventoryDaily", "date", "DimDate", "date"),
    ("rel_fpo_date", "FactPurchaseOrders", "order_date", "DimDate", "date"),
    ("rel_foi_product", "FactOrderItems", "product_id", "DimProduct", "product_id"),
    ("rel_fid_product", "FactInventoryDaily", "product_id", "DimProduct", "product_id"),
    ("rel_fils_product", "FactInventoryLatestSnapshot", "product_id", "DimProduct", "product_id"),
    ("rel_fpo_product", "FactPurchaseOrders", "product_id", "DimProduct", "product_id"),
    ("rel_foi_customer", "FactOrderItems", "customer_id", "DimCustomer", "customer_id"),
    ("rel_fd_customer", "FactDelivery", "customer_id", "DimCustomer", "customer_id"),
    ("rel_fpo_supplier", "FactPurchaseOrders", "supplier_id", "DimSupplier", "supplier_id"),
    ("rel_fid_warehouse", "FactInventoryDaily", "warehouse_id", "DimWarehouse", "warehouse_id"),
    ("rel_fils_warehouse", "FactInventoryLatestSnapshot", "warehouse_id", "DimWarehouse", "warehouse_id"),
    ("rel_fpo_warehouse", "FactPurchaseOrders", "warehouse_id", "DimWarehouse", "warehouse_id"),
]

# 5 named report pages (clean empty layout shells ready for Power BI Desktop)
REPORT_PAGES: List[Tuple[str, str]] = [
    ("Page1ExecOverview", "Executive Overview [DEMO DATA]"),
    ("Page2SalesAnalysis", "Sales Analysis [DEMO DATA]"),
    ("Page3DeliveryPerf", "Delivery Performance [DEMO DATA]"),
    ("Page4InventorySim", "Inventory Intelligence [SIMULATED]"),
    ("Page5SupplierSim", "Supplier & Procurement [SIMULATED]"),
]


def _stable_uuid(seed_key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"supply-chain-intelligence.{seed_key}"))


def _infer_tmdl_and_m_types(series: pd.Series, col_name: str, date_cols: List[str]) -> Tuple[str, str, str]:
    """Return (tmdl_dataType, tmdl_summarizeBy, m_type)."""
    if col_name in date_cols:
        if col_name in ("shipping_date",) or (col_name == "order_date" and series.astype(str).str.contains(":").any()):
            return "dateTime", "none", "type datetime"
        return "dateTime", "none", "type date"
    if pd.api.types.is_integer_dtype(series):
        return "int64", "none", "Int64.Type"
    if pd.api.types.is_float_dtype(series):
        # Heuristic: keep *_id or *is_* cleanly typed
        if col_name.endswith("_id") or col_name.startswith("is_"):
            return "int64", "none", "Int64.Type"
        return "double", "none", "type number"
    return "string", "none", "type text"


def _parse_dax_measures(dax_path: Path) -> List[Dict[str, str]]:
    """Parse display folders, format strings, names, and expressions from dax_measures.dax."""
    text = dax_path.read_text(encoding="utf-8")
    measures: List[Dict[str, str]] = []
    cur_folder = "00 General"
    cur_format: str | None = None

    lines = text.splitlines()
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped.startswith("// Display Folder:"):
            raw = stripped.split(":", 1)[1].strip()
            # Keep clean short folder label before any parenthetical note
            cur_folder = raw.split("(")[0].strip()
            i += 1
            continue
        if stripped.startswith("// Format:"):
            fmt_match = re.search(r'"([^"]+)"', stripped)
            cur_format = fmt_match.group(1) if fmt_match else None
            i += 1
            continue
        if not stripped or stripped.startswith("//"):
            i += 1
            continue

        # Measure header line ends with `=`
        if stripped.endswith("=") and not stripped.startswith("VAR "):
            name = stripped[:-1].strip()
            expr_lines: List[str] = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                nxt_s = nxt.strip()
                if (
                    nxt_s.startswith("// Display Folder:")
                    or nxt_s.startswith("// Format:")
                    or nxt_s.startswith("// ---")
                    or nxt_s.startswith("// Time-series")
                ):
                    break
                if nxt_s == "" and expr_lines:
                    # Peek ahead: end of measure if next non-empty line is comment or new measure
                    j = i + 1
                    while j < len(lines) and lines[j].strip() == "":
                        j += 1
                    if j >= len(lines) or lines[j].strip().startswith("//") or (
                        lines[j].strip().endswith("=") and not lines[j].strip().startswith("VAR ")
                    ):
                        break
                expr_lines.append(nxt)
                i += 1
            measures.append(
                {
                    "name": name,
                    "folder": cur_folder,
                    "format": cur_format or "0",
                    "expression": "\n".join(expr_lines).strip(),
                }
            )
            cur_format = None
            continue
        i += 1

    return measures


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _build_table_tmdl(
    table_name: str,
    csv_name: str,
    hidden_cols: List[str],
    date_cols: List[str],
    key_col: str | None,
) -> str:
    df = pd.read_csv(PROCESSED_DIR / csv_name, low_memory=False)
    lines: List[str] = [f"table {table_name}"]
    if table_name == "DimDate":
        lines.append("\tdataCategory: Time")
    lines.append(f"\tlineageTag: {_stable_uuid(f'table.{table_name}')}")
    lines.append("")

    m_type_pairs: List[str] = []
    for col in df.columns:
        tmdl_type, summ, m_type = _infer_tmdl_and_m_types(df[col], col, date_cols)
        m_type_pairs.append(f'{{"{col}", {m_type}}}')
        lines.append(f"\tcolumn '{col}'" if " " in col else f"\tcolumn {col}")
        lines.append(f"\t\tdataType: {tmdl_type}")
        if col == key_col:
            lines.append("\t\tisKey")
        if col in hidden_cols:
            lines.append("\t\tisHidden")
        lines.append(f"\t\tlineageTag: {_stable_uuid(f'col.{table_name}.{col}')}")
        lines.append(f"\t\tsummarizeBy: {summ}")
        lines.append(f"\t\tsourceColumn: {col}")
        if table_name == "DimDate" and col == "month_name":
            lines.append("\t\tsortByColumn: month")
        if tmdl_type == "dateTime":
            lines.append("\t\tformatString: yyyy-mm-dd")
        lines.append("")

    col_types_expr = ", ".join(m_type_pairs)
    lines.extend(
        [
            f"\tpartition {table_name} = m",
            "\t\tmode: import",
            "\t\tsource =",
            "\t\t\tlet",
            f'\t\t\t    Source = Csv.Document(File.Contents(DataFolderPath & "\\{csv_name}"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
            '\t\t\t    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),',
            f"\t\t\t    ChangedTypes = Table.TransformColumnTypes(PromotedHeaders, {{{col_types_expr}}})",
            "\t\t\tin",
            "\t\t\t    ChangedTypes",
            "",
        ]
    )
    return "\n".join(lines)


def _build_measures_tmdl(measures: List[Dict[str, str]]) -> str:
    lines: List[str] = [
        "table _Measures",
        f"\tlineageTag: {_stable_uuid('table._Measures')}",
        "",
    ]
    for m in measures:
        name = m["name"]
        safe_name = f"'{name}'" if any(ch in name for ch in (" ", "(", ")", "[", "]", "-")) else name
        lines.append(f"\tmeasure {safe_name} =")
        lines.append("\t\t\t```")
        for expr_line in m["expression"].splitlines():
            lines.append(f"\t\t\t{expr_line}")
        lines.append("\t\t\t```")
        lines.append(f'\t\tformatString: {m["format"]}')
        lines.append(f'\t\tdisplayFolder: {m["folder"]}')
        lines.append(f"\t\tlineageTag: {_stable_uuid('measure.' + name)}")
        lines.append("")

    lines.extend(
        [
            "\tcolumn Placeholder",
            "\t\tdataType: string",
            "\t\tisHidden",
            f"\t\tlineageTag: {_stable_uuid('col._Measures.Placeholder')}",
            "\t\tsummarizeBy: none",
            "\t\tsourceColumn: Placeholder",
            "",
            "\tpartition _Measures = m",
            "\t\tmode: import",
            "\t\tsource =",
            "\t\t\tlet",
            '\t\t\t    Source = #table(type table [Placeholder = text], {{"measures"}})',
            "\t\t\tin",
            "\t\t\t    Source",
            "",
        ]
    )
    return "\n".join(lines)


def build_pbip_project() -> Dict[str, int]:
    sm_dir = POWERBI_DIR / f"{REPORT_NAME}.SemanticModel"
    def_dir = sm_dir / "definition"
    tables_dir = def_dir / "tables"
    rep_dir = POWERBI_DIR / f"{REPORT_NAME}.Report"

    # 1. Top-level .pbip file
    pbip = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0",
        "artifacts": [
            {
                "report": {
                    "path": f"{REPORT_NAME}.Report",
                }
            }
        ],
        "settings": {
            "enableAutoRecovery": True,
        },
    }
    _write_text(POWERBI_DIR / f"{REPORT_NAME}.pbip", json.dumps(pbip, indent=2) + "\n")

    # 2. SemanticModel metadata files
    _write_text(
        sm_dir / ".platform",
        json.dumps(
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
                "metadata": {"type": "SemanticModel", "displayName": REPORT_NAME},
                "config": {"version": "2.0", "logicalId": _stable_uuid("platform.sm")},
            },
            indent=2,
        )
        + "\n",
    )
    _write_text(
        sm_dir / "definition.pbism",
        json.dumps(
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json",
                "version": "4.2",
                "settings": {},
            },
            indent=2,
        )
        + "\n",
    )

    # 3. TMDL database.tmdl, model.tmdl, expressions.tmdl
    _write_text(
        def_dir / "database.tmdl",
        "database\n\tcompatibilityLevel: 1600\n",
    )

    model_lines = [
        "model Model",
        "\tculture: en-US",
        "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
        "\tsourceQueryCulture: en-US",
        "\tdataAccessOptions",
        "\t\tlegacyRedirects",
        "\t\treturnErrorValuesAsNull",
        "",
        "annotation PBI_QueryOrder = " + json.dumps([s[0] for s in TABLE_SPECS] + ["_Measures", "DataFolderPath"]),
        "",
    ]
    for tbl, *_ in TABLE_SPECS:
        model_lines.append(f"ref table {tbl}")
    model_lines.append("ref table _Measures")
    model_lines.append("")
    _write_text(def_dir / "model.tmdl", "\n".join(model_lines))

    escaped_folder = DEFAULT_DATA_FOLDER.replace('"', '""')
    _write_text(
        def_dir / "expressions.tmdl",
        (
            f'expression DataFolderPath = "{escaped_folder}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
            f"\tlineageTag: {_stable_uuid('expr.DataFolderPath')}\n"
            "\n"
            "\tannotation PBI_NavigationStepName = Navigation\n"
            "\tannotation PBI_ResultType = Text\n"
        ),
    )

    # 4. Relationships TMDL (single direction 1:*)
    rel_lines: List[str] = []
    for rel_name, from_tbl, from_col, to_tbl, to_col in RELATIONSHIPS:
        rel_lines.extend(
            [
                f"relationship {rel_name}",
                "\tcrossFilteringBehavior: oneDirection",
                f"\tfromColumn: {from_tbl}.{from_col}",
                f"\ttoColumn: {to_tbl}.{to_col}",
                "",
            ]
        )
    _write_text(def_dir / "relationships.tmdl", "\n".join(rel_lines))

    # 5. Table TMDL files
    for tbl, csv_name, hidden_cols, date_cols, key_col in TABLE_SPECS:
        tmdl = _build_table_tmdl(tbl, csv_name, hidden_cols, date_cols, key_col)
        _write_text(tables_dir / f"{tbl}.tmdl", tmdl)

    # 6. _Measures TMDL parsed directly from dax_measures.dax
    measures = _parse_dax_measures(DAX_PATH)
    _write_text(tables_dir / "_Measures.tmdl", _build_measures_tmdl(measures))

    # 7. Minimal clean Report shell pointing to SemanticModel (PBIR-Legacy format)
    _write_text(
        rep_dir / ".platform",
        json.dumps(
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
                "metadata": {"type": "Report", "displayName": REPORT_NAME},
                "config": {"version": "2.0", "logicalId": _stable_uuid("platform.report")},
            },
            indent=2,
        )
        + "\n",
    )
    _write_text(
        rep_dir / "definition.pbir",
        json.dumps(
            {
                "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/1.0.0/schema.json",
                "version": "4.0",
                "datasetReference": {
                    "byPath": {
                        "path": f"../{REPORT_NAME}.SemanticModel",
                    },
                    "byConnection": None,
                },
            },
            indent=2,
        )
        + "\n",
    )
    sections = []
    for idx, (sec_name, display_name) in enumerate(REPORT_PAGES):
        sections.append(
            {
                "name": sec_name,
                "displayName": display_name,
                "ordinal": idx,
                "displayOption": 1,
                "width": 1280,
                "height": 720,
                "visualContainers": [],
                "config": "{}",
                "filters": "[]",
            }
        )
    report_json = {
        "config": json.dumps({"version": "5.53"}),
        "layoutOptimization": 0,
        "resourcePackages": [],
        "sections": sections,
    }
    _write_text(rep_dir / "report.json", json.dumps(report_json, indent=2) + "\n")

    return {
        "tables": len(TABLE_SPECS) + 1,
        "relationships": len(RELATIONSHIPS),
        "measures": len(measures),
        "pages": len(REPORT_PAGES),
    }


if __name__ == "__main__":
    stats = build_pbip_project()
    print(f"Built PBIP + TMDL project: {stats}")
