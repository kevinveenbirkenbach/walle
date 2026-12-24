import argparse
import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from contextlib import closing
from itertools import pairwise
from pathlib import Path

DAY = 86400
MILLION = 1_000_000
TARGET = re.compile(
    r"/(?:opt/data|srv|etc|run|sys|proc|api|ocs|repos|remote\.php|_matrix)/[\w./-]+"
)
VARIABLE = re.compile(r"\d+|[0-9a-f]{8,}")
FAILURE = re.compile(
    r"\w+(?:Error|Exception)\b|command not found|Permission denied"
    r"|No such file or directory|timed out|rate limit"
)
CALLS = (
    "SELECT session_id, tool_calls FROM messages"
    " WHERE role = 'assistant' AND timestamp >= ? AND tool_calls IS NOT NULL ORDER BY id"
)
RESULTS = (
    "SELECT tool_name, content FROM messages"
    " WHERE role = 'tool' AND timestamp >= ? AND content IS NOT NULL"
    " AND tool_name NOT IN ('skill_view', 'session_search', 'read_file', 'search_files')"
)
USAGE = (
    "SELECT source, model, billing_provider, count(*), sum(api_call_count),"
    " coalesce(sum(input_tokens), 0), coalesce(sum(output_tokens), 0),"
    " coalesce(sum(cache_read_tokens), 0) FROM sessions"
    " WHERE started_at >= ? AND api_call_count > 0"
    " GROUP BY source, model, billing_provider ORDER BY sum(api_call_count) DESC"
)


def parsed(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def calls(rows):
    for session, text in rows:
        for call in parsed(text) or []:
            function = call.get("function") or {}
            arguments = parsed(function.get("arguments"))
            arguments = arguments if isinstance(arguments, dict) else {}
            if function.get("name") != "tool_call":
                yield session, function.get("name"), arguments
                continue
            for inner in arguments.get("calls") or []:
                yield session, inner.get("name"), inner.get("arguments") or {}


def targets(arguments):
    text = " ".join(value for value in arguments.values() if isinstance(value, str))
    return {VARIABLE.sub("N", found).rstrip("./-") for found in TARGET.findall(text)}


class Repeats:
    def __init__(self):
        self.count = Counter()
        self.sessions = defaultdict(set)

    def add(self, key, session):
        self.count[key] += 1
        self.sessions[key].add(session)

    def rows(self, least, top):
        ranked = sorted(self.count, key=lambda key: (-len(self.sessions[key]), -self.count[key], key))
        kept = [key for key in ranked if len(self.sessions[key]) >= least]
        return [
            {"what": key, "calls": self.count[key], "sessions": len(self.sessions[key])}
            for key in kept[:top]
        ]


def chains(names):
    found = Repeats()
    for session, used in names.items():
        for before, after in pairwise(used):
            if before != after:
                found.add(f"{before} > {after}", session)
    return found


def failures(rows):
    found = Counter()
    for tool, content in rows:
        match = FAILURE.search(content.replace("\\n", " "))
        if match and '"exit_code": 0' not in content:
            found[f"{tool}: {match[0]}"] += 1
    return found


def cost_of(prices, provider, model):
    vendor, slash, short = model.partition("/")
    if slash and vendor in prices:
        provider, model = vendor, short
    known = (prices.get(provider) or {}).get("models") or {}
    return (known.get(model) or {}).get("cost")


def price(prices, provider, model, tokens):
    cost = cost_of(prices, provider, model)
    if not cost or "input" not in cost or "output" not in cost:
        return None
    cached = cost.get("cache_read")
    rates = (cost["input"], cost["output"], cost["input"] if cached is None else cached)
    return round(sum(rate * count for rate, count in zip(rates, tokens, strict=True)) / MILLION, 2)


def usage(rows, prices):
    keys = ("source", "model", "provider", "sessions", "requests", "input", "output", "cached")
    report = []
    for row in rows:
        entry = dict(zip(keys, row, strict=True))
        entry["list_price_usd"] = price(prices, entry["provider"], entry["model"], row[5:])
        report.append(entry)
    return report


def listed(prices, rows):
    found = {}
    for provider in sorted({row["provider"] for row in rows if row["provider"] in prices}):
        for name, model in (prices[provider].get("models") or {}).items():
            cost = model.get("cost") or {}
            if "input" in cost and "output" in cost:
                found[f"{provider}: {name}"] = [cost["input"], cost["output"]]
    return dict(sorted(found.items(), key=lambda item: sum(item[1])))


def review(database, since, prices, limits):
    touched, skills, names = Repeats(), Repeats(), defaultdict(list)
    for session, name, arguments in calls(database.execute(CALLS, (since,))):
        names[session].append(name)
        if name == "skill_view":
            skills.add(arguments.get("name"), session)
            continue
        for target in targets(arguments):
            touched.add(target, session)
    models = usage(database.execute(USAGE, (since,)), prices)
    return {
        "calls": sum(map(len, names.values())),
        "targets": touched.rows(*limits),
        "chains": chains(names).rows(*limits),
        "skills": skills.rows(*limits),
        "failures": failures(database.execute(RESULTS, (since,))).most_common(limits[1]),
        "models": models,
        "listed_usd_per_million": listed(prices, models),
    }


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--prices", type=Path, required=True)
    parser.add_argument("--days", type=float, required=True)
    parser.add_argument("--least", type=int, required=True)
    parser.add_argument("--top", type=int, required=True)
    return parser.parse_args()


def main():
    args = arguments()
    prices = json.loads(args.prices.read_text())
    with closing(sqlite3.connect(f"{args.database.resolve().as_uri()}?mode=ro", uri=True)) as database:
        report = review(database, time.time() - args.days * DAY, prices, (args.least, args.top))
    if not report["calls"]:
        print(json.dumps({"wakeAgent": False}))
        return
    print(json.dumps({"days": args.days, **report}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
