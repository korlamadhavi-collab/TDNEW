"""
Generate a cross-dataset linked-accounts view keyed by SSN.

For every SSN that appears in more than one record (within or across
TD / Credit / Recovery datasets), this script builds:

  - ssn_linked_accounts.json   — one entry per SSN with all linked accounts
  - ssn_linked_summary.csv     — one row per SSN with counts per dataset
  - ssn_linked_flat.json       — flat list of all records enriched with
                                  source_dataset + ssn_link_count fields

Usage:
    python scripts/generate_ssn_linked_dataset.py
"""
from __future__ import annotations
import csv
import json
from collections import defaultdict
from pathlib import Path

# ── dataset sources ──────────────────────────────────────────────────────────
SOURCES = [
    {
        "name": "td",
        "files": {
            "small":  "benchmark-data/small_input.json",
            "medium": "benchmark-data/medium_input.json",
            "large":  "benchmark-data/large_input.json",
        },
    },
    {
        "name": "credit",
        "files": {
            "small":  "benchmark-data/credit/small_input.json",
            "medium": "benchmark-data/credit/medium_input.json",
            "large":  "benchmark-data/credit/large_input.json",
        },
    },
    {
        "name": "recovery",
        "files": {
            "small":  "benchmark-data/recovery/small_input.json",
            "medium": "benchmark-data/recovery/medium_input.json",
            "large":  "benchmark-data/recovery/large_input.json",
        },
    },
]

# ── key fields to carry into the linked view per dataset ─────────────────────
COMMON_FIELDS = ["record_id", "account_id", "tradeline_id", "ssn",
                 "product_type", "state_code", "zip_code",
                 "reporting_date", "account_status", "dispute_flag"]

EXTRA_FIELDS = {
    "td":       ["credit_limit", "current_balance", "available_credit",
                 "past_due_amount", "delinquency_bucket", "payment_status"],
    "credit":   ["loan_amount", "current_balance", "monthly_payment",
                 "interest_rate", "past_due_amount", "delinquency_bucket",
                 "payment_status", "origination_date", "maturity_date"],
    "recovery": ["charged_off_amount", "recovered_amount", "outstanding_balance",
                 "settled_amount", "recovery_status", "collection_agency",
                 "charge_off_date", "last_payment_date", "legal_action_flag"],
}


def _pick_fields(record: dict, dataset: str) -> dict:
    fields = COMMON_FIELDS + EXTRA_FIELDS.get(dataset, [])
    return {f: record.get(f) for f in fields}


def load_all_records() -> list[dict]:
    """Load every record from every size/dataset, tagging source_dataset and size."""
    all_records: list[dict] = []
    for source in SOURCES:
        for size, path in source["files"].items():
            p = Path(path)
            if not p.exists():
                print(f"  [WARN] missing {path}, skipping")
                continue
            records = json.loads(p.read_text())
            for r in records:
                ssn = r.get("ssn")
                if not ssn:
                    continue
                entry = _pick_fields(r, source["name"])
                entry["source_dataset"] = source["name"]
                entry["source_size"]    = size
                all_records.append(entry)
    return all_records


def build_linked(all_records: list[dict]) -> dict[str, list[dict]]:
    """Group records by SSN."""
    index: dict[str, list[dict]] = defaultdict(list)
    for r in all_records:
        index[r["ssn"]].append(r)
    return index


def main():
    out_dir = Path("benchmark-data/ssn-linked")
    out_dir.mkdir(parents=True, exist_ok=True)

    print("Loading records from all datasets...")
    all_records = load_all_records()
    print(f"  Total records loaded: {len(all_records)}")

    linked = build_linked(all_records)

    # ── filter: only SSNs with 2+ linked accounts ────────────────────────────
    multi_linked = {ssn: accts for ssn, accts in linked.items() if len(accts) > 1}
    print(f"  SSNs with 2+ linked accounts: {len(multi_linked)}")

    # ── ssn_linked_accounts.json ─────────────────────────────────────────────
    linked_accounts_out = []
    for ssn, accounts in sorted(multi_linked.items()):
        datasets_present = sorted({a["source_dataset"] for a in accounts})
        linked_accounts_out.append({
            "ssn":              ssn,
            "total_accounts":   len(accounts),
            "datasets_present": datasets_present,
            "cross_dataset":    len(datasets_present) > 1,
            "accounts":         accounts,
        })

    (out_dir / "ssn_linked_accounts.json").write_text(
        json.dumps(linked_accounts_out, indent=2)
    )
    print(f"  Written: ssn_linked_accounts.json ({len(linked_accounts_out)} SSN groups)")

    # ── ssn_linked_summary.csv ───────────────────────────────────────────────
    csv_path = out_dir / "ssn_linked_summary.csv"
    with csv_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["ssn", "total_accounts", "td_count",
                         "credit_count", "recovery_count",
                         "cross_dataset", "datasets_present"])
        for entry in linked_accounts_out:
            accts = entry["accounts"]
            writer.writerow([
                entry["ssn"],
                entry["total_accounts"],
                sum(1 for a in accts if a["source_dataset"] == "td"),
                sum(1 for a in accts if a["source_dataset"] == "credit"),
                sum(1 for a in accts if a["source_dataset"] == "recovery"),
                entry["cross_dataset"],
                "|".join(entry["datasets_present"]),
            ])
    print(f"  Written: ssn_linked_summary.csv")

    # ── ssn_linked_flat.json — all records enriched with link metadata ────────
    flat_records = []
    ssn_link_count = {ssn: len(accts) for ssn, accts in linked.items()}
    for r in all_records:
        enriched = dict(r)
        enriched["ssn_link_count"]    = ssn_link_count[r["ssn"]]
        enriched["ssn_is_shared"]     = ssn_link_count[r["ssn"]] > 1
        flat_records.append(enriched)

    (out_dir / "ssn_linked_flat.json").write_text(
        json.dumps(flat_records, indent=2)
    )
    print(f"  Written: ssn_linked_flat.json ({len(flat_records)} total records)")

    # ── console summary ───────────────────────────────────────────────────────
    cross = sum(1 for e in linked_accounts_out if e["cross_dataset"])
    within = len(linked_accounts_out) - cross
    print(f"\nSummary")
    print(f"  Cross-dataset SSN links (TD+Credit+Recovery): {cross}")
    print(f"  Within-dataset SSN duplicates only:           {within}")

    # top 5 most linked SSNs
    top5 = sorted(linked_accounts_out, key=lambda x: x["total_accounts"], reverse=True)[:5]
    print(f"\n  Top 5 most-linked SSNs:")
    for e in top5:
        print(f"    {e['ssn']}  ->  {e['total_accounts']} accounts  "
              f"across {e['datasets_present']}")

    print(f"\nOutput written to benchmark-data/ssn-linked/")


if __name__ == "__main__":
    main()
