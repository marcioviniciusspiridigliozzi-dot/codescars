import csv, gzip, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    with gzip.open(os.path.join(ROOT, "data", "tabela.csv.gz"), "rt", encoding="utf-8") as f:
        rows = list(csv.reader(f, delimiter=";"))[1:]
    lines = ["CODES = {"] + [f"    {c!r}: {d!r}," for c, d in rows] + ["}"]
    with open(os.path.join(ROOT, "app", "codes_gen.py"), "w") as out:
        out.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
