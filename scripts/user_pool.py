"""
Shared user pool for TD, Credit, and Recovery dataset generators.

One SSN = one real person. Users are pre-generated and reused across
datasets so cross-dataset SSN matches represent the same individual,
not a data quality defect.

~30% of users appear in multiple datasets (cross-dataset customers).
"""
from __future__ import annotations
import random

# Total pool size — large enough to cover all three large datasets
POOL_SIZE = 8000

# Fraction of pool assigned to each dataset overlap bucket
# A user can be td-only, credit-only, recovery-only, or any combination
_OVERLAP_BUCKETS = [
    ("td",),                        # 25%
    ("credit",),                    # 25%
    ("recovery",),                  # 20%
    ("td", "credit"),               # 10%
    ("td", "recovery"),             # 8%
    ("credit", "recovery"),         # 7%
    ("td", "credit", "recovery"),   # 5%
]
_BUCKET_WEIGHTS = [25, 25, 20, 10, 8, 7, 5]


def _ssn(rng: random.Random, used: set[str]) -> str:
    while True:
        ssn = f"{rng.randint(100,999):03d}-{rng.randint(10,99):02d}-{rng.randint(1000,9999):04d}"
        if ssn not in used:
            used.add(ssn)
            return ssn


def build_user_pool(seed: int = 42) -> list[dict]:
    """
    Returns a list of user dicts:
        { ssn, first_name_initial, state_code, zip_code, datasets: [str] }
    SSNs are globally unique across the entire pool.
    """
    rng = random.Random(seed)
    used_ssns: set[str] = set()

    VALID_STATES = [
        "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN","IA",
        "KS","KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ",
        "NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT",
        "VA","WA","WV","WI","WY","DC",
    ]

    users = []
    for _ in range(POOL_SIZE):
        bucket = rng.choices(_OVERLAP_BUCKETS, weights=_BUCKET_WEIGHTS, k=1)[0]
        users.append({
            "ssn":       _ssn(rng, used_ssns),
            "state_code": rng.choice(VALID_STATES),
            "zip_code":   f"{rng.randint(10000, 99999):05d}",
            "datasets":  list(bucket),
        })
    return users


def users_for_dataset(users: list[dict], dataset: str) -> list[dict]:
    """Return only users eligible for a given dataset."""
    return [u for u in users if dataset in u["datasets"]]
