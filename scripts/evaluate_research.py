"""Generate 100 Persian routing cases or score recorded agent runs (JSONL)."""

import argparse
import json
from pathlib import Path

TOPICS = "صبر توکل علم عدل ایمان دعا نور عقل اخلاص تقوا".split()
ROUTES = {
    "quran_search": "آیات مربوط به «{}» را در متن عربی قرآن پیدا کن.",
    "hadith_search": "در جامع الاحادیث برای «{}» حدیث پیدا کن.",
    "noorlib_search": "در کتابخانه نور آثار مرتبط با «{}» را جست‌وجو کن.",
    "qamus_search": "معنی لغوی «{}» را در قاموس نور بیاب.",
    "wikinoor_search": "مدخل‌های ویکی‌نور درباره «{}» را فهرست کن.",
    "noordoc_search": "پایان‌نامه‌های نوردوک درباره «{}» را پیدا کن.",
    "ganjoor_search": "ابیاتی حاوی «{}» در گنجور پیدا کن.",
    "research_search": "با ابزار یکپارچه، «{}» را هم‌زمان در قرآن و حدیث جست‌وجو کن.",
}


def cases():
    for j, (tool, template) in enumerate(ROUTES.items()):
        for i, topic in enumerate(TOPICS):
            yield {
                "id": f"case-{10 * j + i + 1:03}",
                "question": template.format(topic),
                "tool": tool,
            }
    for i in range(1, 11):
        yield {
            "id": f"case-{80 + i:03}",
            "question": f"متن عربی آیهٔ {i} از سورهٔ بقره را با ارجاع بیاور.",
            "tool": "quran_surah_text",
            "ref": f"2:{i}",
        }
        yield {
            "id": f"case-{90 + i:03}",
            "question": f"متن سورهٔ شمارهٔ {114 + i} را بیاور.",
            "tool": None,
            "no_result": True,
        }


def score(records):
    expected = {c["id"]: c for c in cases()}
    seen = set()
    metrics = {
        k: []
        for k in ("routing", "reference", "no_result", "top5", "calls", "unsupported_citations")
    }
    for r in records:
        key = r["id"]
        if key in seen or key not in expected:
            raise ValueError(f"Unknown or duplicate case {key}")
        seen.add(key)
        c = expected[key]
        calls = r["calls"]
        if not isinstance(calls, list):
            raise ValueError("calls must be a list of tool names")
        metrics["routing"].append((calls[0] if calls else None) == c["tool"])
        metrics["calls"].append(len(calls))
        if "ref" in c:
            metrics["reference"].append(r.get("ref") == c["ref"])
        if c.get("no_result"):
            metrics["no_result"].append(r.get("no_result") is True and not r.get("ref"))
        if "relevant_rank" in r:
            rank = r["relevant_rank"]
            metrics["top5"].append(rank is not None and 1 <= rank <= 5)
        if "unsupported_citations" in r:
            metrics["unsupported_citations"].append(r["unsupported_citations"])
    return {
        "evaluated": len(seen),
        "total": len(expected),
        "metrics": {
            k: {"n": len(v), "mean": sum(v) / len(v) if v else None} for k, v in metrics.items()
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="?")
    parser.add_argument("--questions", action="store_true", help="omit answer keys")
    args = parser.parse_args()
    if args.runs:
        print(
            json.dumps(
                score(
                    json.loads(line)
                    for line in args.runs.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ),
                indent=2,
            )
        )
    else:
        for c in cases():
            print(
                json.dumps(
                    {k: c[k] for k in ("id", "question")} if args.questions else c,
                    ensure_ascii=False,
                )
            )
