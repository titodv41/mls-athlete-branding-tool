"""Engagement metrics. Descriptive only: no causal interpretation, no imputation."""
from __future__ import annotations

ENGAGEMENT_RATE_LABEL = "capture_time_follower_normalized_engagement_pct"
ENGAGEMENT_RATE_DESCRIPTION = (
    "(likes + comments) / follower snapshot x 100, using counts and followers observed at capture time. "
    "This is NOT engagement at publication: counts accumulate after posting and followers change over time. "
    "Undefined (blank) when likes, comments, or a positive follower snapshot is missing."
)


def total_visible_interactions(likes: int | None, comments: int | None) -> int | None:
    if likes is None or comments is None:
        return None
    return likes + comments


def capture_time_engagement_pct(likes: int | None, comments: int | None, followers: int | None) -> float | None:
    total = total_visible_interactions(likes, comments)
    if total is None or followers is None or followers <= 0:
        return None
    return round(total / followers * 100, 4)
