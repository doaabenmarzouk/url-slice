"""Generate traffic on the url-slice API to fill the Grafana dashboard.

Usage:
    python scripts/traffic.py
    python scripts/traffic.py --base-url http://localhost:8000 --count 300 --delay 0.05
"""
import argparse
import random
import string
import time

import httpx


def random_code(n: int = 6) -> str:
    return "".join(random.choices(string.ascii_letters + string.digits, k=n))


def main() -> None:
    parser = argparse.ArgumentParser(description="url-slice traffic generator")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--count", type=int, default=200, help="number of rounds")
    parser.add_argument("--delay", type=float, default=0.05, help="seconds between rounds")
    args = parser.parse_args()

    stats: dict[int, int] = {}
    codes: list[str] = []

    def record(response: httpx.Response) -> httpx.Response:
        stats[response.status_code] = stats.get(response.status_code, 0) + 1
        return response

    with httpx.Client(base_url=args.base_url, timeout=5, follow_redirects=False) as client:
        for _ in range(args.count):
            # 1. create a short URL
            r = record(client.post(
                "/shorten",
                json={"original_url": f"https://example.com/{random_code(8)}"},
            ))
            if r.status_code == 200:
                codes.append(r.json()["short_url"])

            # 2. follow existing short URLs (redirects)
            if codes:
                record(client.get(f"/{random.choice(codes)}"))

            # 3. unknown code (404, shows up as a WARNING log and a 4xx metric)
            if random.random() < 0.2:
                record(client.get(f"/{random_code()}"))

            time.sleep(args.delay)

    print("Done. Responses by status code:")
    for status, n in sorted(stats.items()):
        print(f"  {status}: {n}")


if __name__ == "__main__":
    main()