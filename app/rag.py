"""Tiny retrieval layer. No vector database, no embeddings service.

The corpus is a handful of policy documents, so a TF-IDF cosine over paragraph
chunks is enough, costs nothing, and keeps the demo honest about what the model
was actually shown.
"""
import math
import os
import re
from collections import Counter

WORD = re.compile(r"[a-z0-9]+")
STOP = set(
    "a an the is are was were be been being to of in on for and or if then than that this these those it its "
    "as at by with from we you they he she i not no do does did can could will would should may might have has "
    "had about into over under out up down".split())


def _terms(text):
    return [w for w in WORD.findall(text.lower()) if w not in STOP and len(w) > 2]


class Chunk:
    __slots__ = ("cid", "source", "text", "tf", "norm")

    def __init__(self, cid, source, text):
        self.cid = cid
        self.source = source
        self.text = text
        counts = Counter(_terms(text))
        self.tf = counts
        self.norm = 0.0


class Retriever:
    def __init__(self, docs_dir):
        self.chunks = []
        self.idf = {}
        self.loaded = False
        self.load(docs_dir)

    def load(self, docs_dir):
        try:
            files = sorted(f for f in os.listdir(docs_dir)
                           if f.endswith((".md", ".txt")))
        except OSError:
            files = []

        for name in files:
            path = os.path.join(docs_dir, name)
            try:
                with open(path, encoding="utf-8") as fh:
                    raw = fh.read()
            except OSError:
                continue
            for para in [p.strip() for p in raw.split("\n\n") if p.strip()]:
                if len(para) < 40:
                    continue
                self.chunks.append(Chunk(len(self.chunks), name, para))

        total = max(len(self.chunks), 1)
        df = Counter()
        for chunk in self.chunks:
            df.update(set(chunk.tf))
        self.idf = {t: math.log((1 + total) / (1 + n)) + 1.0 for t, n in df.items()}

        for chunk in self.chunks:
            norm = 0.0
            for term, count in chunk.tf.items():
                weight = (1 + math.log(count)) * self.idf.get(term, 1.0)
                norm += weight * weight
            chunk.norm = math.sqrt(norm) or 1.0

        self.loaded = bool(self.chunks)

    def retrieve(self, question, k=3):
        if not self.chunks:
            return [], 0.0
        q_counts = Counter(_terms(question))
        if not q_counts:
            return [], 0.0

        scored = []
        total_terms = len(q_counts)
        for chunk in self.chunks:
            score = 0.0
            matched = 0
            for term, count in q_counts.items():
                if term in chunk.tf:
                    matched += 1
                    qw = (1 + math.log(count)) * self.idf.get(term, 1.0)
                    cw = (1 + math.log(chunk.tf[term])) * self.idf.get(term, 1.0)
                    score += qw * cw
            if score > 0:
                # A chunk that covers more of the question beats a long chunk that
                # repeats two of its words. Without this, baggage rules win every
                # question that happens to mention "sleeper class".
                coverage = matched / total_terms
                # The file name is a strong topical hint in a small corpus.
                # "tatkal-rules.md" should win a question about tatkal charges even
                # when a long baggage paragraph repeats the words "sleeper class".
                title_terms = set(_terms(chunk.source.replace("-", " ").replace(".md", "")))
                topical = 1.25 if (title_terms & set(q_counts)) else 1.0
                scored.append(((score / chunk.norm) * (0.45 + 0.55 * coverage) * topical, chunk))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        top = scored[:k]
        best = top[0][0] if top else 0.0
        return [chunk for _, chunk in top], round(min(best, 1.0), 3)
