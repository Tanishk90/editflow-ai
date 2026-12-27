import re

from app.schemas import ImportantMoment, SceneSegment, SubtitleSegment


HOOK_KEYWORDS = re.compile(
    r"\b(secret|important|mistake|tip|step|why|how to|best|warning|remember|key|summary|first|finally|never|always)\b",
    re.IGNORECASE,
)


def detect_important_moments(
    duration_seconds: float,
    scenes: list[SceneSegment],
    transcript: list[SubtitleSegment],
    max_moments: int = 8,
) -> list[ImportantMoment]:
    """Rank engaging moments using hook keywords, speech density, and scene changes."""
    if duration_seconds <= 1.0:
        return []

    candidates: list[ImportantMoment] = []

    # 1. Score transcript segments for hook keywords & speech density
    for seg in transcript:
        dur = max(0.3, seg.end_sec - seg.start_sec)
        words = len(seg.text.split())
        wps = words / dur
        hook_hits = len(HOOK_KEYWORDS.findall(seg.text))
        score = min(1.0, 0.35 + hook_hits * 0.25 + min(0.35, wps * 0.1))
        if hook_hits > 0 or wps >= 2.2:
            reason = (
                f"High hook salience ({hook_hits} key phrase(s))"
                if hook_hits > 0
                else "High spoken energy & pacing"
            )
            candidates.append(
                ImportantMoment(
                    start_sec=round(seg.start_sec, 2),
                    end_sec=round(min(duration_seconds, max(seg.start_sec + 1.0, seg.end_sec)), 2),
                    score=round(score, 2),
                    reason=reason,
                )
            )

    # 2. If few transcript candidates, highlight opening & active scene transitions
    if len(candidates) < 2 and scenes:
        for sc in scenes[:5]:
            if sc.duration_sec >= 1.0:
                candidates.append(
                    ImportantMoment(
                        start_sec=sc.start_sec,
                        end_sec=round(min(sc.end_sec, sc.start_sec + 4.0), 2),
                        score=0.65 if sc.scene_index == 0 else 0.55,
                        reason="Opening hook" if sc.scene_index == 0 else f"Scene {sc.scene_index + 1} visual transition",
                    )
                )

    # Sort descending by score and filter overlapping windows
    candidates.sort(key=lambda m: (-m.score, m.start_sec))
    selected: list[ImportantMoment] = []
    for cand in candidates:
        overlaps = any(not (cand.end_sec <= s.start_sec or cand.start_sec >= s.end_sec) for s in selected)
        if not overlaps:
            selected.append(cand)
        if len(selected) >= max_moments:
            break

    selected.sort(key=lambda m: m.start_sec)
    return selected
