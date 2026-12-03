"""Build the outside-check sample from public LendingClub loan data.

Source: LendingClub's public loan records (US, issued 2007 to 2016, every loan finished: fully paid or charged
off), in the widely used 396,030-row extract `lending_club_loan_two.csv`. That extract adds a made-up street
address to each row; it is not used. Job titles are reduced to "given or not" so no free text is kept.

Keeps 4,454 loans (the same size as the main dataset), drawn at random with a fixed seed, with these columns:
loan_amnt, term, emp_length, home_ownership, annual_inc, issue_d, loan_status, dti, earliest_cr_line, pub_rec,
revol_bal, purpose, has_emp_title.

    python scripts/build_external_sample.py path/to/lending_club_loan_two.csv
"""

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "external" / "lending_club_4454.csv"
COLS = ["loan_amnt", "term", "emp_title", "emp_length", "home_ownership", "annual_inc", "issue_d", "loan_status",
        "dti", "earliest_cr_line", "pub_rec", "revol_bal", "purpose"]


def main(src):
    df = pd.read_csv(src, usecols=COLS)
    df = df[(df.annual_inc > 0) & (df.dti >= 0) & (df.dti < 100)
            & df.loan_status.isin(["Fully Paid", "Charged Off"])]
    df["has_emp_title"] = df.emp_title.notna().astype(int)
    sample = df.drop(columns=["emp_title"]).sample(4454, random_state=2026).reset_index(drop=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    sample.to_csv(OUT, index=False)
    print(f"{len(df):,} usable loans; wrote {len(sample):,} to {OUT.relative_to(ROOT)}; "
          f"charged off {(sample.loan_status == 'Charged Off').mean():.1%}")


if __name__ == "__main__":
    main(sys.argv[1])
