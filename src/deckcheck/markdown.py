"""Write a report as Markdown, so it can be read without running anything."""
from __future__ import annotations

NAMES = {"conflict": "Same number, two values", "maths": "Numbers that don't add up",
         "contradiction": "Claims the deck contradicts", "claim": "Claims without enough proof"}


def _quote(e: dict) -> str:
    source = " (read from a picture)" if e["source"] == "picture" else ""
    return f'> Slide {e["page"]}: "{e["quote"]}"{source}'


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def to_markdown(report: dict) -> str:
    deck, made = report["deck"], report["made"]
    out = [f"# {deck['name']}", "",
           f"{deck['pages']} slides. Read by {', '.join(made['models']) or 'no model'} in {made['seconds']} seconds"
           f"{', with answers saved from an earlier run' if made.get('saved_answers') else ''}. "
           f"{report['quotes']['kept']} quotes found in the deck, {len(report['quotes']['rejected'])} thrown out.", "",
           "## The three numbers", ""]
    for figure in report["figures"]:
        best = figure["best"]
        if not best:
            out += [f"**{figure['title']}:** not found in the deck.", ""]
            continue
        when = f", {best['period']}" if best["period"] else ""
        out += [f"**{figure['title']}:** {best['value']} ({best['label']}{when}, {best['kind']})", "",
                _quote(best["evidence"]), ""]
        for other in figure["others"]:
            when = f", {other['period']}" if other["period"] else ""
            out += [f"- Also: {other['value']} ({other['label']}{when}, {other['kind']}), slide "
                    f"{other['evidence']['page']}: \"{other['evidence']['quote']}\""]
        if figure["note"]:
            out += ["", figure["note"]]
        out.append("")
    out += ["## Problems", ""]
    for kind, name in NAMES.items():
        items = [f for f in report["findings"] if f["kind"] == kind]
        if not items:
            continue
        out += [f"### {name}", ""]
        for item in items:
            out += [f"**{item['title']}** ({item['severity']})", "", item["explanation"], ""]
            for quote in dict.fromkeys(_quote(e) for e in item["evidence"] + item.get("proof", [])):
                out += [quote, ">"]
            out[-1] = ""
            if item.get("ask_for"):
                out += [f"Ask for: {item['ask_for']}", ""]
    fine = report["fine"]
    if any(fine.values()):
        out += ["## Checked and fine", ""]
        out += [f"- {s['explanation']}" for s in fine["sums"]]
        out += [f"- {c['title']}: {c['explanation']}" for c in fine["claims"]]
        out += [f"- {d['metric']}: {' and '.join(p['value'] for p in d['places'])}. {d['reason']}"
                for d in fine["different_dates"]]
        out.append("")
    covered = [g for g in report["gaps"] if g["status"] != "missing"]
    out += ["## What the deck leaves out", ""]
    out += [f"- **{g['title']}:** {g['still_unknown']}" for g in report["gaps"] if g["status"] == "missing"] or ["Nothing on the checklist is missing."]
    out += ["", "In the deck:", ""] if covered else []
    for g in covered:
        partly = f" Partly: {g['still_unknown']}" if g["status"] == "partly" else ""
        out.append(f"- **{g['title']}:** slide {g['evidence']['page']}, \"{g['evidence']['quote']}\"{partly}")
    out += ["", "## Questions for the founder", ""]
    out += [f"{n}. {q['text']}" for n, q in enumerate(report["questions"], 1)]
    out += ["", "## Every number in the deck", "", "| What it measures | Value | When | Kind | Slide | In a problem |", "|---|---|---|---|---|---|"]
    out += [f"| {_cell(r['metric'])} | {_cell(r['value'])} | {_cell(r['period'])} | {r['kind']} | {r['page']} | {'yes' if r['finding'] else ''} |"
            for r in report["numbers"]]
    out.append("")
    if report["asked"]:
        out += ["## Questions asked", ""]
        for a in report["asked"]:
            out += [f"**{a['question']}**", "", a["answer"], ""]
            for e in a["evidence"]:
                out += [_quote(e), ">"]
            out[-1] = ""
    out += ["## Retrieved chunks", "",
            "What the search returned for each question. The AI answered from these pieces only.", ""]
    for search in (report["searches"] + [f["search"] for f in report["findings"] if "search" in f]
                   + [g["search"] for g in report["gaps"]] + [a["search"] for a in report["asked"]]):
        out += [f"### {search['question']}", "", "| Slide | Match | Used | Text |", "|---|---|---|---|"]
        for c in search["chunks"]:
            text = _cell(" / ".join(c["text"].splitlines()))
            out.append(f"| {c['page']} | {c['score']:.2f} | {'yes' if c['used'] else ''} | {text} |")
        out.append("")
    if report["quotes"]["rejected"]:
        out += ["## Quotes thrown out", "", "The AI gave these quotes, but they are not in the deck.", ""]
        out += [f"- Slide {r['page']}: \"{r['quote']}\" ({r['for']})" for r in report["quotes"]["rejected"]]
        out.append("")
    return "\n".join(out)
