"""
Generate benchmark datasets for the Credit (personal loan / line of credit) DQ pipeline.
Produces small (100), medium (1000), and large (5000) row datasets with seeded defects.

Usage:
    python scripts/generate_credit_data.py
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
_ALL_USERS    = build_user_pool(seed=42)
_CREDIT_USERS = users_for_dataset(_ALL_USERS, "credit")


VALID_STATES = [
    "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN","IA",
    "KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ",
    "NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT",
    "VA","WA","WV","WI","WY","DC",
]
KNOWN_STATES  = ["CA", "NY", "TX", "FL", "IL", "WA", "GA", "OH", "PA", "AZ"]
UNKNOWN_STATES = [s for s in VALID_STATES if s not in KNOWN_STATES]

LOAN_TYPES        = ["PERSONAL_LOAN", "LINE_OF_CREDIT", "INSTALLMENT_LOAN"]
ACCOUNT_STATUSES  = ["OPEN", "CLOSED", "DELINQUENT", "CHARGED_OFF", "FROZEN"]
PAYMENT_STATUSES  = ["CURRENT", "30_DAYS", "60_DAYS", "90_DAYS", "120_DAYS", "CHARGE_OFF"]
DELINQUENCY_MAP   = {s: s for s in PAYMENT_STATUSES}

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
    "bus_payment_exceeds_balance",
    "bus_missing_close_date",
    "bus_delinquency_mismatch",
    "state_no_rule",
]
DEFECT_WEIGHTS = [55, 5, 3, 3, 2, 4, 3, 3, 3, 3, 2, 2, 3, 2, 2, 2]


def _ssn() -> str:
    if random.random() < _SSN_REUSE_RATE:
        return random.choice(SHARED_SSN_POOL)
    return f"{random.randint(100,999):03d}-{random.randint(10,99):02d}-{random.randint(1000,9999):04d}"


def _clean_record(record_id: str, account_id: str, tradeline_id: str, state_code: str, ssn: str) -> dict:
    loan_amount      = round(random.uniform(1000, 50000), 2)
    current_balance  = round(random.uniform(0, loan_amount), 2)
    monthly_payment  = round(loan_amount / random.randint(12, 84), 2)
    payment_status   = random.choice(PAYMENT_STATUSES)
    past_due_amount  = 0.0 if payment_status == "CURRENT" else round(random.uniform(0, current_balance), 2)
    account_status   = random.choice(["OPEN", "DELINQUENT", "FROZEN"])
    reporting_date   = (TODAY - timedelta(days=random.randint(0, 730))).isoformat()
    origination_date = (TODAY - timedelta(days=random.randint(365, 2000))).isoformat()
    maturity_date    = (TODAY + timedelta(days=random.randint(30, 1825))).isoformat()

    return {
        "record_id":        record_id,
        "account_id":       account_id,
        "tradeline_id":     tradeline_id,
        "ssn":              ssn,
        "product_type":     random.choice(LOAN_TYPES),
        "state_code":       state_code,
        "zip_code":         f"{random.randint(10000, 99999):05d}",
        "reporting_date":   reporting_date,
        "origination_date": origination_date,
        "maturity_date":    maturity_date,
        "account_status":   account_status,
        "payment_status":   payment_status,
        "loan_amount":      loan_amount,
        "current_balance":  current_balance,
        "monthly_payment":  monthly_payment,
        "past_due_amount":  past_due_amount,
        "delinquency_bucket": DELINQUENCY_MAP[payment_status],
        "interest_rate":    round(random.uniform(3.0, 29.99), 4),
        "dispute_flag":     random.choice([True, False]),
        "close_date":       None,
    }


def _inject_defect(record: dict, defect: str) -> tuple[dict, str]:
    r = dict(record)

    if defect == "schema_missing_field":
        r.pop(random.choice(["account_id", "tradeline_id", "loan_amount", "reporting_date"]), None)
        return r, "FAIL"

    elif defect == "schema_type_mismatch":
        r["loan_amount"] = "not_a_number"
        return r, "FAIL"

    elif defect == "schema_date_format":
        r["reporting_date"] = "15/01/2026"
        return r, "FAIL"

    elif defect == "schema_invalid_enum":
        r["product_type"] = "MORTGAGE"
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

    elif defect == "bus_payment_exceeds_balance":
        r["monthly_payment"] = round(r["current_balance"] + random.uniform(100, 1000), 2)
        return r, "FAIL"

    elif defect == "bus_missing_close_date":
        r["account_status"] = "CLOSED"
        r["close_date"] = None
        return r, "FAIL"

    elif defect == "bus_delinquency_mismatch":
        r["payment_status"] = "CURRENT"
        r["delinquency_bucket"] = random.choice(["30_DAYS", "60_DAYS", "90_DAYS"])
        r["past_due_amount"] = 0.0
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
        record_id    = f"CR_{i+1:05d}"
        tradeline_id = str(uuid.uuid4())
        user         = random.choice(_CREDIT_USERS)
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
    out_dir = Path("benchmark-data/credit")
    out_dir.mkdir(parents=True, exist_ok=True)

    for name, size in [("small", 100), ("medium", 1000), ("large", 5000)]:
        records, truth = generate_dataset(size, name)
        (out_dir / f"{name}_input.json").write_text(json.dumps(records, indent=2))
        (out_dir / f"{name}_truth.json").write_text(json.dumps(truth, indent=2))

        defect_counts  = Counter(t["defect_category"] for t in truth)
        outcome_counts = Counter(t["expected_outcome"] for t in truth)
        print(f"\nCREDIT {name.upper()} ({size} records)")
        print(f"  Expected outcomes: {dict(outcome_counts)}")
        print(f"  Defect categories: {dict(defect_counts)}")

    print("\nCredit datasets written to benchmark-data/credit/")


if __name__ == "__main__":
    main()
