"""
Generate benchmark datasets for the Recovery (charged-off / collections) DQ pipeline.
Produces small (100), medium (1000), and large (5000) row datasets with seeded defects.

Usage:
    python scripts/generate_recovery_data.py
"""
from __future__ import annotations
import json
import random
import uuid
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).parent))
from user_pool import build_user_pool, users_for_dataset

random.seed(42)

# Build shared user pool once — SSN is unique per user across all datasets
_ALL_USERS      = build_user_pool(seed=42)
_RECOVERY_USERS = users_for_dataset(_ALL_USERS, "recovery")

VALID_STATES = [
    "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN","IA",
    "KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ",
    "NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT",
    "VA","WA","WV","WI","WY","DC",
]
KNOWN_STATES   = ["CA", "NY", "TX", "FL", "IL", "WA", "GA", "OH", "PA", "AZ"]
UNKNOWN_STATES = [s for s in VALID_STATES if s not in KNOWN_STATES]

RECOVERY_STATUSES   = ["IN_COLLECTIONS", "SETTLED", "WRITTEN_OFF", "LEGAL_ACTION", "REPAID"]
COLLECTION_AGENCIES = ["AGENCY_A", "AGENCY_B", "AGENCY_C", "AGENCY_D", "INTERNAL"]
PRODUCT_TYPES       = ["CREDIT_CARD", "PERSONAL_LOAN", "LINE_OF_CREDIT", "INSTALLMENT_LOAN"]

TODAY = date(2026, 3, 1)

DEFECT_CATEGORIES = [
    "clean",
    "schema_missing_field",
    "schema_type_mismatch",
    "schema_date_format",
    "schema_invalid_enum",
    "dq_null_mandatory",
    "dq_null_ssn",
    "dq_invalid_ssn_format",
    "dq_duplicate_account",
    "dq_invalid_state",
    "dq_invalid_zip",
    "dq_future_date",
    "bus_recovery_exceeds_charged_off",
    "bus_missing_charge_off_date",
    "bus_invalid_agency",
    "bus_settled_amount_mismatch",
    "state_no_rule",
]
DEFECT_WEIGHTS = [53, 5, 3, 3, 2, 4, 3, 3, 3, 3, 2, 2, 3, 3, 2, 2, 2]


def _ssn() -> str:
    if random.random() < _SSN_REUSE_RATE:
        return random.choice(SHARED_SSN_POOL)
    return f"{random.randint(100,999):03d}-{random.randint(10,99):02d}-{random.randint(1000,9999):04d}"


def _clean_record(record_id: str, account_id: str, tradeline_id: str, state_code: str, ssn: str) -> dict:
    charged_off_amount  = round(random.uniform(500, 30000), 2)
    recovered_amount    = round(random.uniform(0, charged_off_amount * 0.8), 2)
    outstanding_balance = round(charged_off_amount - recovered_amount, 2)
    settled_amount      = round(recovered_amount * random.uniform(0.5, 1.0), 2)
    recovery_status     = random.choice(RECOVERY_STATUSES)
    charge_off_date     = (TODAY - timedelta(days=random.randint(30, 1825))).isoformat()
    reporting_date      = (TODAY - timedelta(days=random.randint(0, 365))).isoformat()
    last_payment_date   = (TODAY - timedelta(days=random.randint(1, 730))).isoformat()

    return {
        "record_id":           record_id,
        "account_id":          account_id,
        "tradeline_id":        tradeline_id,
        "ssn":                 ssn,
        "product_type":        random.choice(PRODUCT_TYPES),
        "state_code":          state_code,
        "zip_code":            f"{random.randint(10000, 99999):05d}",
        "reporting_date":      reporting_date,
        "charge_off_date":     charge_off_date,
        "last_payment_date":   last_payment_date,
        "recovery_status":     recovery_status,
        "collection_agency":   random.choice(COLLECTION_AGENCIES),
        "charged_off_amount":  charged_off_amount,
        "recovered_amount":    recovered_amount,
        "outstanding_balance": outstanding_balance,
        "settled_amount":      settled_amount,
        "dispute_flag":        random.choice([True, False]),
        "legal_action_flag":   recovery_status == "LEGAL_ACTION",
        "close_date":          (TODAY - timedelta(days=random.randint(1, 365))).isoformat()
                               if recovery_status in ("SETTLED", "REPAID", "WRITTEN_OFF") else None,
    }


def _inject_defect(record: dict, defect: str) -> tuple[dict, str]:
    r = dict(record)

    if defect == "schema_missing_field":
        r.pop(random.choice(["account_id", "tradeline_id", "charged_off_amount", "charge_off_date"]), None)
        return r, "FAIL"

    elif defect == "schema_type_mismatch":
        r["charged_off_amount"] = "not_a_number"
        return r, "FAIL"

    elif defect == "schema_date_format":
        r["charge_off_date"] = "15/01/2024"
        return r, "FAIL"

    elif defect == "schema_invalid_enum":
        r["recovery_status"] = "UNKNOWN_STATUS"
        return r, "FAIL"

    elif defect == "dq_null_mandatory":
        r["account_id"] = ""
        return r, "FAIL"

    elif defect == "dq_null_ssn":
        r["ssn"] = None
        return r, "FAIL"

    elif defect == "dq_invalid_ssn_format":
        r["ssn"] = random.choice(["123456789", "12-34-5678", "XXX-XX-XXXX", "000-00-0000"])
        return r, "FAIL"

    elif defect == "dq_duplicate_account":
        return r, "FAIL"

    elif defect == "dq_invalid_state":
        r["state_code"] = random.choice(["ZZ", "XX", "QQ", "99"])
        return r, "FAIL"

    elif defect == "dq_invalid_zip":
        r["zip_code"] = str(random.randint(100, 9999))
        return r, "FAIL"

    elif defect == "dq_future_date":
        r["reporting_date"] = (TODAY + timedelta(days=random.randint(1, 365))).isoformat()
        return r, "FAIL"

    elif defect == "bus_recovery_exceeds_charged_off":
        r["recovered_amount"] = round(r["charged_off_amount"] + random.uniform(100, 5000), 2)
        return r, "FAIL"

    elif defect == "bus_missing_charge_off_date":
        r["charge_off_date"] = None
        return r, "FAIL"

    elif defect == "bus_invalid_agency":
        r["collection_agency"] = "UNKNOWN_AGENCY_XYZ"
        return r, "FAIL"

    elif defect == "bus_settled_amount_mismatch":
        # settled amount exceeds recovered amount — impossible
        r["settled_amount"] = round(r["recovered_amount"] + random.uniform(100, 2000), 2)
        return r, "FAIL"

    elif defect == "state_no_rule":
        r["state_code"] = random.choice(UNKNOWN_STATES)
        return r, "REVIEW_REQUIRED"

    return r, "PASS"


def generate_dataset(size: int, name: str) -> tuple[list[dict], list[dict]]:
    records, truth_labels = [], []
    defect_assignments = random.choices(DEFECT_CATEGORIES, weights=DEFECT_WEIGHTS, k=size)
    duplicate_pool: list[str] = []

    for i, defect in enumerate(defect_assignments):
        record_id    = f"REC_{i+1:05d}"
        tradeline_id = str(uuid.uuid4())
        user         = random.choice(_RECOVERY_USERS)
        state_code   = random.choice(KNOWN_STATES)

        if defect == "dq_duplicate_account" and duplicate_pool:
            account_id = random.choice(duplicate_pool)
        else:
            account_id = str(uuid.uuid4())
            if defect == "dq_duplicate_account":
                duplicate_pool.append(account_id)

        base = _clean_record(record_id, account_id, tradeline_id, state_code, user["ssn"])

        if defect == "clean":
            records.append(base)
            truth_labels.append({"record_id": record_id, "defect_category": "clean", "expected_outcome": "PASS"})
        else:
            modified, expected = _inject_defect(base, defect)
            records.append(modified)
            truth_labels.append({"record_id": record_id, "defect_category": defect, "expected_outcome": expected})

    return records, truth_labels


def main():
    out_dir = Path("benchmark-data/recovery")
    out_dir.mkdir(parents=True, exist_ok=True)

    for name, size in [("small", 100), ("medium", 1000), ("large", 5000)]:
        records, truth = generate_dataset(size, name)
        (out_dir / f"{name}_input.json").write_text(json.dumps(records, indent=2))
        (out_dir / f"{name}_truth.json").write_text(json.dumps(truth, indent=2))

        defect_counts  = Counter(t["defect_category"] for t in truth)
        outcome_counts = Counter(t["expected_outcome"] for t in truth)
        print(f"\nRECOVERY {name.upper()} ({size} records)")
        print(f"  Expected outcomes: {dict(outcome_counts)}")
        print(f"  Defect categories: {dict(defect_counts)}")

    print("\nRecovery datasets written to benchmark-data/recovery/")


if __name__ == "__main__":
    main()
