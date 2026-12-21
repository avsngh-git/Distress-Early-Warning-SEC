"""A local page for blind hand labels: one masked excerpt at a time, three buttons, a CSV.

The page never shows another reader's verdict. Answers are kept in the browser while you
work (so closing the tab loses nothing) and saved with the "Download CSV" button. Put the
CSV in labels/ under the name the page gives it.

Usage: python -m src.labels.hand_label item204 [n] [seed]
Writes data/marts/labels/hand_label_<task>.html; open it in any browser.
"""

import html
import json
import sys

import pandas as pd

from src.labels.prepare import OUT

TASKS = {
    "item204": {
        "title": "Item 2.04 filings: distress or not?",
        "source": OUT / "item204_queue.parquet",
        "question": "Did the company miss a payment, break a loan term, or have to repay "
                    "because its condition got worse?",
        "rules": [
            "<b>Distress</b>: a missed payment, a covenant breach, a notice of default, an "
            "acceleration or forced repayment caused by the company's weakness (for example a "
            "borrowing-base cut, a going-concern trigger or a delisting-triggered put).",
            "<b>Not distress</b>: a merger or change of control, a voluntary redemption or "
            "prepayment, a refinancing, an asset sale, a conversion, or a new loan whose terms "
            "merely include events of default.",
            "<b>Unclear</b>: the text does not say enough to decide.",
        ],
        "answers": ["distress", "not_distress", "unclear"],
        "default_n": 100,
    },
    "going_concern": {
        "title": "10-K going-concern language: does the auditor doubt the company?",
        "source": OUT / "going_concern_sample.parquet",
        "question": "Does the independent auditor's report on this year's financial "
                    "statements say there is substantial doubt about the company's ability "
                    "to continue as a going concern?",
        "rules": [
            "<b>Going concern</b>: the auditor's report itself raises substantial doubt "
            "(usually a paragraph after the opinion, often headed \"Going Concern\").",
            "<b>No going concern</b>: the phrase appears only in risk factors, management's "
            "discussion or the notes, in a hypothetical (\"could raise\"), or the doubt is "
            "said to be alleviated or resolved.",
            "<b>Unclear</b>: the passages do not show whether the auditor said it.",
        ],
        "answers": ["going_concern", "no_going_concern", "unclear"],
        "default_n": 150,
    },
}

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<style>
body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 860px; margin: 2rem auto; padding: 0 1rem;
       color: #1d1d1f; background: #fafafa; }}
.rules {{ background: #fff; border: 1px solid #ddd; border-radius: 8px; padding: .5rem 1rem; }}
.text {{ background: #fff; border: 1px solid #ddd; border-radius: 8px; padding: 1rem;
         white-space: pre-wrap; max-height: 55vh; overflow: auto; }}
.bar {{ display: flex; gap: .5rem; margin: 1rem 0; flex-wrap: wrap; align-items: center; }}
button {{ font: inherit; padding: .5rem 1rem; border-radius: 6px; border: 1px solid #888;
          background: #fff; cursor: pointer; }}
button.chosen {{ background: #1d1d1f; color: #fff; }}
input {{ font: inherit; flex: 1; min-width: 200px; padding: .4rem; }}
.muted {{ color: #666; }}
</style></head><body>
<h1>{title}</h1>
<div class="rules"><p><b>{question}</b></p><ul>{rules}</ul>
<p class="muted">Keys: 1, 2, 3 answer and move on; arrow keys move. Answers stay in this
browser until you download them.</p></div>
<p id="pos" class="muted"></p>
<div class="bar">{buttons}</div>
<div class="bar"><input id="note" placeholder="Optional note"></div>
<div id="text" class="text"></div>
<div class="bar">
  <button onclick="go(-1)">&larr; Previous</button><button onclick="go(1)">Next &rarr;</button>
  <span style="flex:1"></span><button onclick="download()">Download CSV</button>
</div>
<script>
const items = {items};
const answers = {answers};
const key = "hand_label_{task}";
const saved = JSON.parse(localStorage.getItem(key) || "{{}}");
let i = Math.max(0, items.findIndex(x => !saved[x.id]));
function show() {{
  const it = items[i], s = saved[it.id] || {{}};
  document.getElementById("text").textContent = it.excerpt;
  document.getElementById("note").value = s.note || "";
  const done = items.filter(x => saved[x.id]).length;
  document.getElementById("pos").textContent =
    `Excerpt ${{i + 1}} of ${{items.length}} (id ${{it.id}}). ${{done}} answered.`;
  answers.forEach(a =>
    document.getElementById("b_" + a).classList.toggle("chosen", s.answer === a));
}}
function answer(a) {{
  saved[items[i].id] = {{answer: a, note: document.getElementById("note").value}};
  localStorage.setItem(key, JSON.stringify(saved));
  go(1);
}}
function go(d) {{ i = Math.min(items.length - 1, Math.max(0, i + d)); show(); }}
document.getElementById("note").addEventListener("change", () => {{
  const id = items[i].id;
  if (saved[id]) {{ saved[id].note = document.getElementById("note").value;
                   localStorage.setItem(key, JSON.stringify(saved)); }}
}});
document.addEventListener("keydown", e => {{
  if (e.target.tagName === "INPUT") return;
  const n = Number(e.key);
  if (n >= 1 && n <= answers.length) answer(answers[n - 1]);
  if (e.key === "ArrowRight") go(1);
  if (e.key === "ArrowLeft") go(-1);
}});
function download() {{
  const esc = v => '"' + String(v ?? "").replaceAll('"', '""') + '"';
  const rows = [["reading_id", "answer", "note"]].concat(
    items.filter(x => saved[x.id]).map(x => [x.id, saved[x.id].answer, saved[x.id].note]));
  const blob = new Blob([rows.map(r => r.map(esc).join(",")).join("\\n") + "\\n"],
                        {{type: "text/csv"}});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "hand_labels_{task}.csv";
  a.click();
}}
show();
</script></body></html>
"""


def build(task: str, n: int | None = None, seed: int = 2026) -> None:
    spec = TASKS[task]
    df = pd.read_parquet(spec["source"]).drop_duplicates("reading_id")
    sample = df.sample(n=min(n or spec["default_n"], len(df)), random_state=seed)
    items = [{"id": r.reading_id, "excerpt": r.excerpt} for r in sample.itertuples()]
    page = PAGE.format(
        title=html.escape(spec["title"]), question=html.escape(spec["question"]),
        rules="".join(f"<li>{r}</li>" for r in spec["rules"]),
        buttons="".join(f'<button id="b_{a}" onclick="answer(\'{a}\')">{k}. '
                        f'{a.replace("_", " ")}</button>'
                        for k, a in enumerate(spec["answers"], 1)),
        # Keep "</script>" inside an excerpt from closing the page's script.
        items=json.dumps(items).replace("</", "<\\/"),
        answers=json.dumps(spec["answers"]), task=task)
    dest = OUT / f"hand_label_{task}.html"
    dest.write_text(page)
    pd.DataFrame({"reading_id": sample["reading_id"]}).to_csv(
        OUT / f"hand_label_{task}_ids.csv", index=False)
    print(f"{dest}: {len(items)} excerpts (seed {seed})")


if __name__ == "__main__":
    args = sys.argv[1:]
    build(args[0], int(args[1]) if len(args) > 1 else None,
          int(args[2]) if len(args) > 2 else 2026)
