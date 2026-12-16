"""Read-only validation against the public board APIs."""
import json
from time import perf_counter

import httpx

from .discovery import evaluate, fetch
from .seed import BOARDS


def main():
    result = []
    for provider, slug, company in BOARDS:
        source = dict(provider=provider, slug=slug, company=company, id=slug)
        start = perf_counter()
        try:
            listings = fetch(source)
            candidates = [job for job in listings if evaluate(job, [], {})["qualified"]]
            result.append(dict(company=company, provider=provider, listings=len(listings),
                               prospective_matches=len(candidates), seconds=round(perf_counter() - start, 2)))
        except httpx.HTTPStatusError as error:
            result.append(dict(company=company, provider=provider, status=error.response.status_code))
        except (httpx.RequestError, ValueError):
            result.append(dict(company=company, provider=provider, status="request or parse failed"))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
