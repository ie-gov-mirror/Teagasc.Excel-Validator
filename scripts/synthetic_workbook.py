#!/usr/bin/env python3
import argparse
import random
import string
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd


def random_string(length: int) -> str:
    return "".join(random.choices(string.ascii_letters, k=length))


def random_date(start: datetime, end: datetime) -> str:
    delta = end - start
    offset = random.randrange(delta.days)
    return (start + timedelta(days=offset)).date().isoformat()


def build_dataframe(rows: int, columns: int) -> pd.DataFrame:
    data = {}
    start = datetime(2010, 1, 1)
    end = datetime(2030, 12, 31)
    for index in range(columns):
        name = f"Column_{index + 1}"
        kind = index % 4
        if kind == 0:
            data[name] = [random.randint(0, 1_000_000) for _ in range(rows)]
        elif kind == 1:
            data[name] = [round(random.random() * 1000, 3) for _ in range(rows)]
        elif kind == 2:
            data[name] = [random_string(10) for _ in range(rows)]
        else:
            data[name] = [random_date(start, end) for _ in range(rows)]
    return pd.DataFrame(data)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a synthetic Excel workbook for stress tests.")
    parser.add_argument("--rows", type=int, default=1000, help="Number of rows to generate.")
    parser.add_argument("--columns", type=int, default=100, help="Number of columns to generate.")
    parser.add_argument("--output", type=Path, default=Path("artifacts/stress.xlsx"), help="Destination .xlsx path.")
    args = parser.parse_args()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    df = build_dataframe(args.rows, args.columns)
    df.to_excel(args.output, index=False)
    print(f"Wrote workbook with {args.rows} rows x {args.columns} columns to {args.output}")


if __name__ == "__main__":
    main()

