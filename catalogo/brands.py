import re
from typing import NamedTuple
from unicodedata import combining, normalize

from django.conf import settings
from django.templatetags.static import static


WHITE_BRAND_LOGOS = {"bvlgari", "jaeger-lecoultre", "richard-mille", "seiko"}
BRAND_WORD = re.compile(r"[^\W_]+")
BRAND_ALIASES = {"iwc": "iwcschaffhausen"}


def fold_text(value):
    decomposed = normalize("NFD", value.casefold())
    without_accents = "".join(character for character in decomposed if not combining(character))
    return " ".join(without_accents.split())


def brand_key(folded_name):
    key = "".join(BRAND_WORD.findall(folded_name))
    return BRAND_ALIASES.get(key, key)


class BrandMatch(NamedTuple):
    name: str
    start: int
    end: int

    def remaining_terms(self, query):
        before, after = query[:self.start], query[self.end:]
        # Remove separators attached to the brand, including the hyphen in searches like "Seiko-5".
        if before and not before[-1].isspace():
            before = re.sub(r"[\W_]+$", "", before)
        if after and not after[0].isspace():
            after = re.sub(r"^[\W_]+", "", after)
        return before.split() + after.split()


def _brand_spans(query, max_length):
    words = list(BRAND_WORD.finditer(query))
    for index, first in enumerate(words):
        key = ""
        for word in words[index:]:
            key += word[0]
            if len(key) > max_length:
                break
            yield key, first.start(), word.end()


def _edit_distance(left, right):
    """Count insertions, deletions, substitutions and adjacent transpositions."""
    two_rows_back = []
    previous = list(range(len(right) + 1))
    for row, left_letter in enumerate(left, 1):
        current = [row]
        for column, right_letter in enumerate(right, 1):
            edits = min(current[-1] + 1, previous[column] + 1, previous[column - 1] + (left_letter != right_letter))
            if row > 1 and column > 1 and left_letter == right[column - 2] and right_letter == left[row - 2]:
                edits = min(edits, two_rows_back[column - 2] + 1)
            current.append(edits)
        two_rows_back, previous = previous, current
    return previous[-1]


def _unique_brand_match(matches):
    if len({match.name for match in matches}) == 1:
        return max(matches, key=lambda match: match.end - match.start)


def _similar_brand(spans, brands):
    closest = []
    best_distance = 2
    for key, start, end in spans:
        if len(key) < 4 or not key.isalpha():
            continue
        for registered_key, name in brands.items():
            limit = min(best_distance, 1 if len(registered_key) < 8 else 2)
            if abs(len(registered_key) - len(key)) > limit:
                continue
            distance = _edit_distance(key, registered_key)
            if distance > limit:
                continue
            if distance < best_distance:
                closest.clear()
                best_distance = distance
            closest.append(BrandMatch(name, start, end))
    return _unique_brand_match(closest)


def find_search_brand(query, catalog_brands, logo_brands):
    if not query:
        return None

    names = {key: name for folded, name in catalog_brands.items() if (key := brand_key(folded))}
    if not names:
        return None
    names.update({alias: names[key] for alias, key in BRAND_ALIASES.items() if key in names})

    spans = list(_brand_spans(query, max(map(len, names)) + 2))
    exact = [BrandMatch(names[key], start, end) for key, start, end in spans if key in names]
    if not exact:
        return _similar_brand(spans, {brand.key: brand.name for brand in logo_brands})

    # Prefer a full name over any shorter name contained in the same part of the search.
    outer = [
        match for match in exact if not any(
            other != match and other.start <= match.start and match.end <= other.end for other in exact
        )
    ]
    match = _unique_brand_match(outer)
    if match:
        typed_key = "".join(BRAND_WORD.findall(query[match.start:match.end]))
        if full_key := BRAND_ALIASES.get(typed_key):
            # A typed abbreviation can also be the start of a misspelled full brand name.
            covering = (span for span in spans if span[1] <= match.start and span[2] >= match.end)
            return _similar_brand(covering, {full_key: match.name}) or match
    return match


def logo_for_brand(brand):
    if brand.logo_file:
        src = settings.MEDIA_URL + brand.logo_file
        preview_src = settings.MEDIA_URL + brand.logo_preview if brand.logo_preview else src
        srcset = ""
        if brand.logo_preview and 0 < brand.logo_preview_width < brand.logo_width:
            srcset = f"{preview_src} {brand.logo_preview_width}w, {src} {brand.logo_width}w"
        return {
            "name": brand.name,
            "slug": brand.logo_file.removesuffix(".webp"),
            "src": src,
            "preview_src": preview_src,
            "srcset": srcset,
        }
    if slug := brand.logo_slug:
        src = static(f"catalogo/marcas/{slug}.webp")
        return {
            "name": brand.name,
            "slug": slug,
            "src": src,
            "preview_src": src,
            "dark_background": slug in WHITE_BRAND_LOGOS,
        }
