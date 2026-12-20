"""Rough token estimate, so a prompt change that doubles the size is visible in review.

This is a heuristic (about four characters per token for English text), not a
tokenizer. It is good enough to spot budget problems and big jumps, not to bill.
"""
import math


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 4) if text else 0
