import argparse
import os
from pathlib import Path

from .store import Store, digest


BOARDS = (
    ("greenhouse", "geotab", "Geotab"),
    ("ashby", "wealthsimple", "Wealthsimple"),
    ("lever", "pointclickcare", "PointClickCare"),
    ("greenhouse", "stripe", "Stripe"),
    ("ashby", "cohere", "Cohere"),
    ("ashby", "1password", "1Password"),
)


def seed_boards(store):
    for provider, slug, company in BOARDS:
        key = digest([provider, slug])
        if not store.get("boards", key):
            store.put("boards", dict(id=key, provider=provider, slug=slug, company=company))
    return len(BOARDS)


def main():
    parser = argparse.ArgumentParser(description="Add example public boards to Orbit.")
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("ORBIT_HOME")
                                                          or Path(os.environ["LOCALAPPDATA"]) / "Orbit"))
    args = parser.parse_args()
    store = Store(args.home)
    print(f"Configured {seed_boards(store)} example boards.")


if __name__ == "__main__":
    main()
