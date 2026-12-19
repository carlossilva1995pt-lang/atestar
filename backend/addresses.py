"""Address suggestions from our own list of mainland Portugal's streets and places.

The list is addresses.db.gz, built from OpenStreetMap by pipeline/build_addresses.py.
Nothing a visitor types here leaves the server.
"""
import gzip
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import unicodedata
from pathlib import Path

LIST = Path(__file__).resolve().parent / "addresses.db.gz"

# As people type them. Only whole words, so "av" also keeps matching "Avintes".
SHORT = {"r": "rua", "av": "avenida", "avª": "avenida", "ave": "avenida", "lg": "largo", "lgo": "largo",
         "pc": "praca", "pca": "praca", "pct": "praceta", "pcta": "praceta", "tv": "travessa",
         "trav": "travessa", "tr": "travessa", "est": "estrada", "estr": "estrada", "al": "alameda",
         "urb": "urbanizacao", "bº": "bairro", "dr": "doutor", "dra": "doutora", "eng": "engenheiro",
         "prof": "professor", "gen": "general", "cap": "capitao", "cmdt": "comandante", "s": "sao",
         "sta": "santa", "sto": "santo", "d": "dom", "n": "nossa", "sra": "senhora"}
SKIP = {"de", "da", "do", "das", "dos", "e"}
POOL = 200  # candidates looked at closely, already in order of importance


def plain(text):
    """'Praça do Comércio' -> 'praca do comercio', as the index holds it."""
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c if c.isalnum() else " " for c in text if not unicodedata.combining(c))


def terms(words):
    """Words -> an FTS5 query. The last word may be unfinished."""
    query = []
    for i, word in enumerate(words):
        last = i == len(words) - 1
        if word in SKIP and not (last and len(words) == 1):
            continue
        options = [f'"{word}"' + ("*" if last else "")]
        if word in SHORT:
            options.append(f'"{SHORT[word]}"')
        query.append(f"({' OR '.join(options)})" if len(options) > 1 else options[0])
    return " AND ".join(query)


def core(words):
    return [SHORT.get(w, w) for w in words if w not in SKIP]


class Addresses:
    def __init__(self, path=LIST):
        """`path` is the packed list, or an SQLite file."""
        path = Path(path)
        if path.suffix == ".gz":
            folder = tempfile.mkdtemp(prefix="atestar-addresses-")
            unpacked = Path(folder) / "addresses.db"
            with gzip.open(path) as source, open(unpacked, "wb") as target:
                shutil.copyfileobj(source, target)
            path = unpacked
        self._lock = threading.Lock()
        self._db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        if path.name == "addresses.db" and "atestar-addresses-" in str(path) and os.name == "posix":
            self._db.execute("SELECT COUNT(*) FROM areas").fetchone()
            shutil.rmtree(path.parent, ignore_errors=True)  # stays readable while open

    def _find(self, match):
        return self._db.execute(
            "SELECT id, title, code, parish, municipality, district, lat, lon FROM places "
            "JOIN areas USING (area) WHERE id IN (SELECT rowid FROM words WHERE words MATCH ? "
            "ORDER BY rowid LIMIT ?) ORDER BY id", (match, POOL)).fetchall()

    def suggest(self, text, count=6):
        """Up to `count` addresses for unfinished text: [{title, detail, label, lat, lon}]."""
        words = plain(text).split()
        found = self._search(words, count)
        # "Rua Garrett 12, Lisboa": the list has no house numbers, so offer the street.
        for i in range(len(words) - 1, 1, -1):
            if not found and re.fullmatch(r"\d{1,4}[a-z]?", words[i]):
                found = self._search(words[:i] + words[i + 1:], count)
        return found

    def _search(self, words, count):
        query = terms(words)
        if not query:
            return []
        typed = core(words)

        def fit(row):
            """Smaller is better; equal rows stay in order of importance."""
            title, town = core(plain(row[1]).split()), core(plain(row[4]).split())
            elsewhere = [w for w in typed if not any(t.startswith(w) for t in title)]
            return (not " ".join(title).startswith(" ".join(typed)),
                    sum(not any(t.startswith(w) for t in town) for w in elsewhere),
                    len(title) + len(elsewhere) - len(typed) if elsewhere else 0)
        with self._lock:
            rows = sorted(self._find(f"{{title}}: ({query})"), key=fit)
            if len(rows) < count:  # "rua garrett lisboa": some words are the town
                # Short numbers are part of a street's name, not a postcode.
                columns = "title area code" if all(len(w) > 2 for w in words if w.isdigit()) \
                    else "title area"
                rows += sorted(self._find(f"{{{columns}}}: ({query})"), key=fit)
        shown = {}
        for row in rows:
            item = self._shown(row)
            shown.setdefault((item["title"], item["detail"]), item)
        return list(shown.values())[:count]

    @staticmethod
    def _shown(row):
        _, title, code, parish, municipality, district, lat, lon = row
        town = " ".join(filter(None, (code, municipality)))
        if title == municipality:
            of = {"Porto": "do", "Guarda": "da"}.get(district, "de")
            detail, town = f"distrito {of} {district}", None
        else:
            detail = ", ".join(filter(None, (parish if parish != municipality else None, town)))
        return dict(title=title, detail=detail, label=", ".join(filter(None, (title, town))),
                    lat=lat, lon=lon)
