import re

WORD_RE = re.compile(r"[a-z0-9]+")
STOP = {"the", "a", "an", "to", "of", "and", "in", "on", "for", "with", "is", "its", "as", "at",
        "by", "from", "new", "says", "after", "how", "why", "what", "it", "this", "that", "be"}


WEAK_END = STOP | {"or", "but", "while", "are", "was", "were", "has", "have", "will", "can", "their",
                  "than", "into", "up", "over", "about", "widely", "more", "most", "which", "where"}


def tokens(text: str) -> set[str]:
    """Content words of a headline, for cheap de-duplication."""
    return {w for w in WORD_RE.findall(text.lower()) if w not in STOP and len(w) > 2}


def short_phrase(text: str, words: int = 12) -> str:
    """At most `words` words, cut at a clause boundary when possible; never an ellipsis."""
    text = " ".join(text.split()).rstrip(".")
    parts = text.split()
    if len(parts) <= words:
        return text
    cut = " ".join(parts[:words])
    for sep in (", ", ": ", "; ", " and ", " while ", " but "):
        head = cut.rsplit(sep, 1)[0] if sep in cut else ""
        if len(head.split()) >= max(4, words // 2):
            return head.rstrip(",;:")
    words_ = cut.split()
    while len(words_) > 3 and words_[-1].lower().strip(",;:") in WEAK_END:
        words_.pop()
    return " ".join(words_).rstrip(",;:")
