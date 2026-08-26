"""Explainable fulfillment-option normalization and weighted scoring."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence


@dataclass(frozen=True)
class ScoringWeights:
    price: float = 0.40
    rating: float = 0.20
    stock: float = 0.15
    shipping: float = 0.25


@dataclass(frozen=True)
class ScoreBreakdown:
    price_score: float
    rating_score: float
    stock_score: float
    shipping_score: float
    final_score: float

    def as_dict(self) -> dict[str, float]:
        return {
            "price_score": self.price_score,
            "rating_score": self.rating_score,
            "stock_score": self.stock_score,
            "shipping_score": self.shipping_score,
            "final_score": self.final_score,
        }


def _normalize(values: Sequence[float], *, lower_is_better: bool) -> list[float]:
    if not values:
        return []
    smallest, largest = min(values), max(values)
    if smallest == largest:
        return [100.0] * len(values)
    span = largest - smallest
    if lower_is_better:
        return [(largest - value) / span * 100 for value in values]
    return [(value - smallest) / span * 100 for value in values]


def score_fulfillment_options(
    options: Sequence[Mapping[str, float]],
    *,
    weights: ScoringWeights | None = None,
) -> list[ScoreBreakdown]:
    """Score options containing price, rating, stock, and shipping_cost.

    Each component is normalized across the supplied eligible options.  This
    deliberately preserves the original prototype's relative-ranking model.
    """

    resolved_weights = weights or ScoringWeights()
    if min(
        resolved_weights.price,
        resolved_weights.rating,
        resolved_weights.stock,
        resolved_weights.shipping,
    ) < 0:
        raise ValueError("Scoring weights cannot be negative.")

    price_scores = _normalize([float(item["price"]) for item in options], lower_is_better=True)
    rating_scores = _normalize([float(item["rating"]) for item in options], lower_is_better=False)
    stock_scores = _normalize([float(item["stock"]) for item in options], lower_is_better=False)
    shipping_scores = _normalize(
        [float(item["shipping_cost"]) for item in options], lower_is_better=True
    )

    return [
        ScoreBreakdown(
            price_score=price_score,
            rating_score=rating_score,
            stock_score=stock_score,
            shipping_score=shipping_score,
            final_score=(
                resolved_weights.price * price_score
                + resolved_weights.rating * rating_score
                + resolved_weights.stock * stock_score
                + resolved_weights.shipping * shipping_score
            ),
        )
        for price_score, rating_score, stock_score, shipping_score in zip(
            price_scores, rating_scores, stock_scores, shipping_scores, strict=True
        )
    ]
