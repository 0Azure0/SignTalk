import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path


MIN_SIMILARITY = 0.78


def _tokens(text):
    normalized = unicodedata.normalize("NFC", text.casefold().replace("_", " "))
    tokens = []
    current_token = []
    for character in normalized:
        if character.isalnum():
            current_token.append(character)
        elif current_token:
            tokens.append("".join(current_token))
            current_token = []
    if current_token:
        tokens.append("".join(current_token))
    return tuple(tokens)


def _format_sentence(text):
    sentence = re.sub(r"\s+", " ", text.strip())
    return re.sub(r"\s+([.,!?;:])", r"\1", sentence)


@dataclass(frozen=True)
class _Candidate:
    sign_text: str
    sign_tokens: tuple
    translation: str
    ambiguous: bool


class SentenceTranslator:
    def __init__(self, parallel_pairs, min_similarity=MIN_SIMILARITY):
        if not 0 <= min_similarity <= 1:
            raise ValueError("min_similarity must be between 0 and 1")

        grouped = {}
        pair_count = 0
        skipped_pair_count = 0
        for vietnamese, vsl in parallel_pairs:
            vietnamese = _format_sentence(vietnamese)
            vsl = _format_sentence(vsl)
            vietnamese_tokens = _tokens(vietnamese)
            sign_tokens = _tokens(vsl)
            if not vietnamese_tokens or not sign_tokens:
                skipped_pair_count += 1
                continue

            group = grouped.setdefault(
                sign_tokens,
                {
                    "sign_text": vsl,
                    "translations": Counter(),
                    "translation_text": {},
                },
            )
            group["translations"][vietnamese_tokens] += 1
            group["translation_text"].setdefault(vietnamese_tokens, vietnamese)
            pair_count += 1

        if not pair_count:
            raise ValueError("Parallel corpus contains no sentence pairs")

        self.min_similarity = min_similarity
        self.skipped_pair_count = skipped_pair_count
        self.candidates = []
        self.exact_matches = {}
        for sign_tokens, group in grouped.items():
            translations = group["translations"]
            highest_count = max(translations.values())
            most_common = [
                tokens for tokens, count in translations.items()
                if count == highest_count
            ]
            candidate = _Candidate(
                sign_text=group["sign_text"],
                sign_tokens=sign_tokens,
                translation=group["translation_text"][most_common[0]],
                ambiguous=len(most_common) > 1,
            )
            self.candidates.append(candidate)
            self.exact_matches[sign_tokens] = candidate

    @classmethod
    def from_files(cls, vietnamese_path, vsl_path):
        vietnamese_lines = Path(vietnamese_path).read_text(
            encoding="utf-8-sig"
        ).splitlines()
        vsl_lines = Path(vsl_path).read_text(encoding="utf-8-sig").splitlines()
        if len(vietnamese_lines) != len(vsl_lines):
            raise ValueError(
                "Vietnamese and VSL corpus files must have the same number of lines"
            )
        return cls(zip(vietnamese_lines, vsl_lines))

    def translate(self, recognized_signs):
        if not recognized_signs or any(
            not isinstance(sign, str) or not sign.strip()
            for sign in recognized_signs
        ):
            raise ValueError("At least one non-empty recognized sign is required")

        query_tokens = tuple(
            token
            for sign in recognized_signs
            for token in _tokens(sign)
        )
        if not query_tokens:
            raise ValueError("Recognized signs contain no translatable words")

        exact = self.exact_matches.get(query_tokens)
        if exact is not None:
            return self._result(exact, 1.0, exact.ambiguous)

        best_candidate = None
        best_score = -1.0
        ambiguous_best = False
        for candidate in self.candidates:
            score = SequenceMatcher(
                None,
                query_tokens,
                candidate.sign_tokens,
                autojunk=False,
            ).ratio()
            if score > best_score:
                best_candidate = candidate
                best_score = score
                ambiguous_best = candidate.ambiguous
            elif score == best_score and best_candidate is not None:
                if candidate.translation != best_candidate.translation:
                    ambiguous_best = True

        if best_candidate is None:
            raise ValueError("Parallel corpus contains no usable sentences")
        if best_score < self.min_similarity:
            return {
                "matched": False,
                "ambiguous": False,
                "translation": None,
                "matched_vsl": best_candidate.sign_text,
                "similarity": best_score,
            }
        return self._result(best_candidate, best_score, ambiguous_best)

    @staticmethod
    def _result(candidate, similarity, ambiguous):
        return {
            "matched": not ambiguous,
            "ambiguous": ambiguous,
            "translation": None if ambiguous else candidate.translation,
            "matched_vsl": candidate.sign_text,
            "similarity": similarity,
        }
