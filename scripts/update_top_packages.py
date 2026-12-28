"""Ručno osvježavanje popisa najpopularnijih PyPI paketa (jedini dio projekta koji dohvaća taj popis).

Pokretanje iz korijena projekta:  python -m scripts.update_top_packages

Izvor: https://github.com/hugovk/top-pypi-packages (preuzimanja u zadnjih 30 dana).
Preuzima se samo JSON s imenima i brojem preuzimanja; ništa se ne instalira niti pokreće.
Rezultat se sprema u harvester/data/top-pypi-packages.json. Ta datoteka NIJE u repozitoriju (u .gitignore je),
jer izvorni repozitorij nema licencu, pa pravo na redistribuciju nije jasno. Detektor čita lokalnu kopiju
i ne treba mrežu; testovi ne trebaju ni datoteku.
"""
import json
from pathlib import Path

from harvester.crawler import fetch
from harvester.similarity import normalize_name

SOURCE_URL = "https://hugovk.github.io/top-pypi-packages/top-pypi-packages.min.json"
LIMIT = 5000
OUTPUT = Path(__file__).resolve().parent.parent / "harvester" / "data" / "top-pypi-packages.json"


def build_dataset(raw: str, limit: int = LIMIT) -> dict:
    """Iz izvornog JSON-a složi popis `limit` normaliziranih imena, poredanih po preuzimanjima."""
    data = json.loads(raw)
    rows = sorted(data["rows"], key=lambda r: r["download_count"], reverse=True)
    names: list[str] = []
    seen: set[str] = set()
    for row in rows:
        name = normalize_name(row["project"])
        if name not in seen:
            seen.add(name)
            names.append(name)
        if len(names) == limit:
            break
    return {
        "source_url": SOURCE_URL,
        "last_update": data["last_update"],
        "count": len(names),
        "packages": names,
    }


def main() -> None:
    dataset = build_dataset(fetch(SOURCE_URL))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(dataset, indent=1) + "\n", encoding="utf-8")
    print(f"spremljeno {dataset['count']} imena (izvor od {dataset['last_update']}) u {OUTPUT}")


if __name__ == "__main__":
    main()
