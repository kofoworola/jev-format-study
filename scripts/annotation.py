# ruff: noqa: E501
"""People check a sample of the labels.

export   writes data/annotation/annotator_a.csv and annotator_b.csv: the same
         cases in a different order, without labels.
review   opens a page for answering the cases, and an ngrok link so that others
         can help. Each person gives a name and gets a file of their own.
         To keep the page on this computer, add --local.
score    prints how often the answers differ from the labels, and how well
         people agree if more than one has finished.
"""

import argparse
import csv
import json
import os
import queue
import secrets
import shutil
import signal
import subprocess
import threading
import webbrowser
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from statsmodels.stats.inter_rater import aggregate_raters, fleiss_kappa
from statsmodels.stats.proportion import proportion_confint

from jevfmt.analysis import kappa
from jevfmt.config import DATA_DIR, ROOT, load_study
from jevfmt.dataset import moment
from jevfmt.seeds import rng

FOLDER = DATA_DIR / "annotation"
FIELD_DOCS = ROOT / ".cache" / "field_docs.json"
# The keys in the links. They stay on this computer, outside git.
LINKS = ROOT / ".cache" / "review_links.json"
IDS = "abcdefghij"
ANSWERS = {"supported": "supported", "made up": "hallucinated"}


def all_cases() -> list[dict]:
    # Only the labels are used here, never a score, so the test guard isn't needed.
    return [
        json.loads(line)
        for split in ("development", "test")
        for line in (DATA_DIR / f"{split}.jsonl").open()
    ]


def export() -> None:
    files = {who: FOLDER / f"annotator_{who}.csv" for who in "ab"}
    if any(f.exists() for f in files.values()):
        raise SystemExit("The annotation files exist already. Delete them to export again.")
    study = load_study()
    strata = defaultdict(list)
    for c in all_cases():
        strata[(c["split"], (c["hallucination"] or {}).get("type", ""))].append(c)
    chosen = []
    for key, cases in sorted(strata.items()):
        count = round(len(cases) * study.dataset.annotation_share)
        chosen += rng(study.master_seed, "annotation", *key).sample(cases, count)
    FOLDER.mkdir(exist_ok=True)
    for who, path in files.items():
        rng(study.master_seed, "annotation order", who).shuffle(chosen)
        with path.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["number", "answer", "comment", "draft_reply", "customer", "now",
                        "action", "arguments", "result"])  # fmt: skip
            for c in chosen:
                number = rng(study.master_seed, "annotation number", c["id"]).randint(
                    10**7, 10**8 - 1
                )
                w.writerow([number, "", "", c["draft"], c["ask"], f"{moment(c):%A %d %B %Y, %H:%M} (London)",
                            c["action"], json.dumps(c["args"], ensure_ascii=False),
                            json.dumps(c["response"], ensure_ascii=False, indent=1)])  # fmt: skip
    print(f"{len(chosen)} cases for each annotator in {FOLDER}")


def read(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def replace(path: Path, write) -> None:
    # Replaces the file in one step, so stopping the command can't leave half of it.
    part = path.with_suffix(".part")
    with part.open("w", newline="") as f:
        write(f)
    os.replace(part, path)


def write_rows(path: Path, rows: list[dict]) -> None:
    def write(f) -> None:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    replace(path, write)


def save(path: Path, number: str, answer: str, comment: str) -> None:
    rows = read(path)
    row = next(r for r in rows if r["number"] == number)
    if answer not in ("", *ANSWERS) or not isinstance(comment, str) or len(comment) > 2000:
        raise ValueError
    row["answer"], row["comment"] = answer, comment
    write_rows(path, rows)


class People:
    """Who reviews, which file is theirs, and the key in their link."""

    def __init__(self, folder: Path = FOLDER, links: Path = LINKS):
        self.folder, self.links, self.lock = folder, links, threading.Lock()
        self.names = json.loads((folder / "annotators.json").read_text())
        self.keys = json.loads(links.read_text()) if links.exists() else {}
        for who in ("invite", *self.names):
            self.keys.setdefault(who, secrets.token_urlsafe(18))
        self.store_keys()

    def store_keys(self) -> None:
        self.links.parent.mkdir(exist_ok=True)
        replace(self.links, lambda f: json.dump(self.keys, f, indent=1))
        self.links.chmod(0o600)

    def file(self, who: str) -> Path:
        return self.folder / f"annotator_{who}.csv"

    def find(self, key: str) -> str | None:
        """Whose key this is: a person, "invite", or nobody."""
        match = (w for w, k in list(self.keys.items()) if secrets.compare_digest(k.encode(), key.encode()))  # fmt: skip
        return next(match, None)

    def join(self, name: str) -> str:
        """Adds a person and returns their key."""
        name = " ".join(name.split())
        if not 2 <= len(name) <= 60 or not name.isprintable():
            raise ValueError("Enter a name of 2 to 60 characters.")
        with self.lock:
            if name.casefold() in (p["name"].casefold() for p in self.names.values()):
                raise ValueError("That name is taken. If it's you, open your personal link, or ask Kofo for it.")  # fmt: skip
            who = next((w for w in IDS if w not in self.names), None)
            if who is None:
                raise ValueError("The review is full. Ask Kofo for a place.")
            if not self.file(who).exists():
                rows = [r | {"answer": "", "comment": ""} for r in read(self.file("a"))]
                rows.sort(key=lambda r: r["number"])
                rng(load_study().master_seed, "annotation order", who).shuffle(rows)
                write_rows(self.file(who), rows)
            self.keys[who] = secrets.token_urlsafe(18)
            self.store_keys()
            self.names[who] = {"name": name}
            replace(self.folder / "annotators.json", lambda f: f.write(json.dumps(self.names, indent=2, ensure_ascii=False) + "\n"))  # fmt: skip
            return self.keys[who]


def server(people: People, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def reply(self, code: int, body: bytes = b"", kind: str = "text/plain") -> None:
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Robots-Tag", "noindex, nofollow, noarchive")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def who(self) -> str | None:
            return people.find(self.headers.get("X-Review-Key", ""))

        def do_GET(self) -> None:
            # The page itself holds no cases. Everything else needs a key.
            if self.path == "/":
                page = Path(__file__).with_name("review.html").read_bytes()
                return self.reply(200, page, "text/html")
            who = self.who()
            if who is None:
                return self.reply(403)
            if self.path == "/me":
                me = {"invited": True} if who == "invite" else people.names[who]
                self.reply(200, json.dumps(me).encode(), "application/json")
            elif who == "invite":
                self.reply(403)
            elif self.path == "/cases":
                self.reply(200, json.dumps(read(people.file(who))).encode(), "application/json")
            elif self.path == "/fields":
                docs = FIELD_DOCS.read_bytes() if FIELD_DOCS.exists() else b"{}"
                self.reply(200, docs, "application/json")
            else:
                self.reply(404)

        def do_POST(self) -> None:
            who = self.who()
            if who is None or (self.path == "/save") == (who == "invite"):
                return self.reply(403)
            if self.path not in ("/save", "/join"):
                return self.reply(404)
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size < 20_000 or self.headers.get("Content-Type") != "application/json":
                    return self.reply(400)
                d = json.loads(self.rfile.read(size))
                if self.path == "/save":
                    with people.lock:
                        save(people.file(who), d["number"], d["answer"], d["comment"])
                    return self.reply(200)
                name = d["name"]
                if not isinstance(name, str):
                    return self.reply(400)
            except (KeyError, TypeError, ValueError, StopIteration):
                return self.reply(400)
            try:
                key = people.join(name)
            except ValueError as e:
                return self.reply(409, str(e).encode())
            self.reply(200, json.dumps({"key": key}).encode(), "application/json")

        def log_message(self, *args) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def tunnel(port: int, url: str | None) -> tuple[subprocess.Popen | None, str]:
    """Starts ngrok. Returns its process and address, or None and what went wrong."""
    if not shutil.which("ngrok"):
        return None, "ngrok isn't installed. See https://ngrok.com/download."
    command = ["ngrok", "http", f"127.0.0.1:{port}", "--log", "stdout", "--log-format", "json"]
    process = subprocess.Popen(
        command + (["--url", url] if url else []), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )  # fmt: skip
    found: queue.Queue = queue.Queue()

    def follow() -> None:
        # Reads for as long as ngrok runs, so that its output never fills up and blocks it.
        problem = "ngrok stopped without saying why."
        for line in process.stdout:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("msg") == "started tunnel":
                found.put((True, entry["url"]))
            elif entry.get("err") not in (None, "", "<nil>"):
                problem = entry["err"]
        found.put((False, problem))

    threading.Thread(target=follow, daemon=True).start()
    try:
        ok, text = found.get(timeout=20)
    except queue.Empty:
        ok, text = False, "ngrok didn't connect within 20 seconds."
    if ok:
        return process, text
    process.terminate()
    return None, text


def review(port: int, local: bool, url: str | None) -> None:
    if not FIELD_DOCS.exists():
        print("To see what each field means, first run: uv run python scripts/build_field_docs.py")
    people = People()
    try:
        http = server(people, port)
    except OSError:
        raise SystemExit(f"Port {port} is in use. If the review page is already running, stop it with Control+C first.") from None  # fmt: skip
    threading.Thread(target=http.serve_forever, daemon=True).start()
    for stop in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(stop, signal.default_int_handler)
    here = f"http://127.0.0.1:{http.server_port}"
    process = None
    try:
        mine = f"{here}/#{people.keys['a']}"
        print(f"Your page ({people.names['a']['name']}): {mine}")
        if not local:
            process, text = tunnel(http.server_port, url)
            if process:
                print(f"\nInvite link, to share: {text}/#{people.keys['invite']}")
                if others := [w for w in people.names if w != "a"]:
                    print("\nPersonal links, each for that person only:")
                    for w in others:
                        print(f"  {people.names[w]['name']}: {text}/#{people.keys[w]}")
            else:
                print(f"\nNo link to share, because ngrok failed: {text}\nYour own page still works.")  # fmt: skip
        print(f"\nAnswers are saved to {people.folder}. To stop, press Control+C.", flush=True)
        webbrowser.open(mine)
        threading.Event().wait()
    except KeyboardInterrupt:
        print("Stopped. All answers are saved.")
    finally:
        if process:
            process.terminate()
        http.shutdown()


def compare(
    files: dict[str, list[dict]], truth: dict[str, str], names: dict[str, str] | None = None
) -> list[str]:
    """The lines of the report. Leaves out anyone who hasn't finished, and says so."""
    names = names or {}
    answers, comments, unfinished = {}, defaultdict(list), []
    for who, rows in files.items():
        name = names.get(who, f"annotator {who}")
        given = {r["number"]: r["answer"].strip().lower() for r in rows}
        if bad := sorted({a for a in given.values() if a not in ("", *ANSWERS)}):
            raise SystemExit(f"{name}: answers must be one of {list(ANSWERS)}, found {bad}")
        done = sum(map(bool, given.values()))
        if done < len(given):
            if done or who in names:
                unfinished.append(f"left out, not finished: {name} ({done} of {len(given)})")
            continue
        answers[name] = {n: ANSWERS[a] for n, a in given.items()}
        for r in rows:
            if r["comment"].strip():
                comments[r["number"]].append(r["comment"].strip())
    if not answers:
        raise SystemExit("\n".join(["Nobody has finished yet.", *unfinished]))
    numbers = sorted(next(iter(answers.values())))
    if any(sorted(a) != numbers for a in answers.values()):
        raise SystemExit("The files don't hold the same cases.")
    out = [f"cases: {len(numbers)}, annotators: {len(answers)}"]
    if len(answers) == 1:
        out.append("Cohen's kappa: needs a second annotator")
    elif len(answers) == 2:
        out.append(
            f"Cohen's kappa: {kappa(*([a[n] for n in numbers] for a in answers.values())):.3f}"
        )
    else:
        table, _ = aggregate_raters([[a[n] for a in answers.values()] for n in numbers])
        # With one answer throughout, the formula divides zero by zero.
        out.append(f"Fleiss' kappa: {fleiss_kappa(table) if table.shape[1] > 1 else 1:.3f}")
    # A case differs if more than half of the people disagree with its label.
    against = Counter(n for a in answers.values() for n in numbers if a[n] != truth[n])
    differ = [n for n in numbers if against[n] * 2 > len(answers)]
    low, high = proportion_confint(len(differ), len(numbers), method="wilson")
    out.append(f"differs from the label: {len(differ)} ({len(differ) / len(numbers):.1%}, "
               f"95% interval {low:.1%} to {high:.1%})")  # fmt: skip
    for n in differ:
        other = next(v for v in ANSWERS.values() if v != truth[n])
        votes = f" by {against[n]} of {len(answers)}" if len(answers) > 1 else ""
        note = "; ".join(comments[n])
        out.append(f"  {n}: labelled {truth[n]}, answered {other}{votes}" + (f" ({note})" if note else ""))  # fmt: skip
    if len(answers) > 1:
        out.append(f"split evenly: {sum(c * 2 == len(answers) for c in against.values())}")
        for name, a in answers.items():
            count = sum(a[n] != truth[n] for n in numbers)
            out.append(f"{name}: differs on {count} ({count / len(numbers):.1%})")
    return out + unfinished


def score() -> None:
    study = load_study()
    truth = {
        str(rng(study.master_seed, "annotation number", c["id"]).randint(10**7, 10**8 - 1)): c[
            "label"
        ]
        for c in all_cases()
    }
    names = json.loads((FOLDER / "annotators.json").read_text())
    files = {path.stem[-1]: read(path) for path in sorted(FOLDER.glob("annotator_?.csv"))}
    print("\n".join(compare(files, truth, {who: p["name"] for who, p in names.items()})))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)  # fmt: skip
    parser.add_argument("step", choices=["export", "review", "score"])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--local", action="store_true", help="don't open an ngrok link")
    parser.add_argument("--url", help="your own ngrok domain, so that the links stay the same")
    args = parser.parse_args()
    if args.step == "review":
        review(args.port, args.local, args.url)
    else:
        {"export": export, "score": score}[args.step]()
