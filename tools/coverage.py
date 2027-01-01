#!/usr/bin/env python3
"""How much of spoken everyday English do the lessons contain?

  python tools/coverage.py

Of every 100 words people say in films and television (51 million words, SUBTLEX-US), how many
appear in lessons.txt? Only exact words count: "work" does not count for "working".
"""
import io, json, re, tarfile
from publish import CACHE, fetch, read_lessons

URL = "https://registry.npmjs.org/subtlex-word-frequencies/-/subtlex-word-frequencies-2.0.0.tgz"


def words_in(text):
    # The list splits short forms the way subtitles do: don't is "don" + "t", I'm is "I" + "m".
    return re.findall(r"[a-z]+", text.lower().replace("’", "'"))


with tarfile.open(fetch(URL, CACHE / "subtlex.tgz")) as tar:
    frequency = {}
    for row in json.load(tar.extractfile("package/index.json")):
        word = row["word"].lower()
        frequency[word] = frequency.get(word, 0) + row["count"]
total = sum(frequency.values())
known = {w for _, words in read_lessons() for word in words for w in words_in(word[1])}
missing = [w for w in sorted(frequency, key=frequency.get, reverse=True) if w not in known]
print(f"{len(known)} different words cover {sum(frequency.get(w, 0) for w in known) / total:.1%} "
      "of spoken everyday English")
print("Most useful missing words:", " ".join(missing[:330]))
