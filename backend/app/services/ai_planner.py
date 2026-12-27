import json
import re
from typing import Any

import httpx

from app.config import settings
from app.schemas import (
    AudioCleanupAction,
    BackgroundMusicAction,
    CropAction,
    EditPlan,
    EditingPresetOut,
    EmphasisMoment,
    LogoOverlayAction,
    ReframeKeyframe,
    RemovePausesAction,
    RemovedSection,
    RetainedClip,
    SmartReframeConfig,
    SubtitleSegment,
    SubtitlesAction,
    TextOverlayAction,
    TimeRange,
    TransitionsAction,
    TrimAction,
    UnsupportedRequest,
    VideoIntelligenceReport,
)


EDITING_PRESETS: dict[str, EditingPresetOut] = {
    "reels_viral": EditingPresetOut(
        id="reels_viral",
        name="Reels / Shorts Viral",
        description="9:16 face-centered vertical reframe, remove pauses & filler words, bold captions, audio cleanup.",
        editing_style="fast_paced",
        aspect_ratio="9:16",
        prompt_template="Remove long pauses and filler words, add English subtitles, normalize audio, reduce background noise, emphasize key moments, and smart-crop to 9:16 vertical.",
    ),
    "youtube_talking_head": EditingPresetOut(
        id="youtube_talking_head",
        name="YouTube Talking Head",
        description="16:9 clean studio cut, silence & filler cleanup, crossfade transitions, crisp audio.",
        editing_style="talking_head",
        aspect_ratio="16:9",
        prompt_template="Remove long pauses, clean background noise, normalize loudness, add crossfade transitions, and add English subtitles.",
    ),
    "podcast_highlights": EditingPresetOut(
        id="podcast_highlights",
        name="Podcast Highlights",
        description="Extracts top engaging moments into a punchy 9:16 clip with captions and callouts.",
        editing_style="highlight_reel",
        aspect_ratio="9:16",
        prompt_template="Keep the most important moments, remove pauses, add English subtitles, normalize loudness, and crop to 9:16.",
    ),
    "clean_tutorial": EditingPresetOut(
        id="clean_tutorial",
        name="Clean Tutorial",
        description="Keeps original screen aspect ratio, removes dead air, normalizes voice, adds readable captions.",
        editing_style="minimal",
        aspect_ratio="original",
        prompt_template="Remove long pauses, add English subtitles, lower background noise, and normalize loudness.",
    ),
}


def list_editing_presets() -> list[EditingPresetOut]:
    return list(EDITING_PRESETS.values())


SYSTEM_PROMPT = """You are EditFlow AI's structured video editing planner.
Convert the user's natural language request + Video Intelligence analysis into a STRICT JSON object matching the EditPlan schema.
NEVER output shell commands, FFmpeg CLI strings, or arbitrary code.
Only select supported fields:
- preset_id: optional string
- editing_style: "talking_head" | "fast_paced" | "cinematic" | "highlight_reel" | "minimal"
- recommended_duration_sec: float | null
- retained_clips: [{start_sec, end_sec, reason, emphasis}]
- removed_sections: [{start_sec, end_sec, reason}]
- emphasis_moments: [{start_sec, end_sec, label, effect ("zoom_in"|"title_callout"|"highlight_caption")}]
- smart_reframe: {enabled, target_aspect_ratio ("original"|"9:16"|"16:9"|"1:1"), default_focus_x_norm (0..1), default_focus_y_norm (0..1), keyframes: []}
- trim: {enabled, start_sec, end_sec, cut_segments: [{start_sec, end_sec}]}
- remove_pauses: {enabled, min_silence_sec (0.3..5.0), silence_threshold_db (-60..-15), padding_sec (0.02..0.5)}
- subtitles: {enabled, language, font_size (14..72), position ("bottom"|"top"|"center"), segments: [{start_sec, end_sec, text}]}
- text_overlays: [{kind ("title"|"overlay"), text, start_sec, end_sec, position, font_size, color}]
- logo_overlay: {enabled, position, scale, opacity}
- crop: {aspect_ratio ("original"|"9:16"|"16:9"|"1:1"), focus ("center"|"top"|"bottom"|"left"|"right")}
- audio_cleanup: {volume_db (-20..20), noise_reduction (bool), normalize_loudness (bool)}
- background_music: {enabled, music_volume (0.05..1.0), original_volume (0.2..2.0), ducking (bool)}
- transitions: {enabled, transition_type ("crossfade"|"fade_black"|"dissolve"), duration_sec (0.2..1.5)}
- unsupported_requests: [{request, reason, suggested_alternative}]
- summary: concise human-readable summary string

If the user asks for anything outside these supported capabilities (deepfake/face swap, object removal, sky/background replacement, 3D CGI, voice cloning, synthetic B-roll, 4K AI upscale/LUTs), add an entry to unsupported_requests explaining why and suggesting a supported alternative.
Return ONLY valid JSON."""


def _parse_time_token(token: str) -> float | None:
    token = token.strip().lower()
    if ":" in token:
        parts = token.split(":")
        try:
            if len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        except ValueError:
            return None
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)?$", token)
    if m:
        return float(m.group(1))
    m_min = re.match(r"^(\d+(?:\.\d+)?)\s*(?:m|min|mins|minute|minutes)$", token)
    if m_min:
        return float(m_min.group(1)) * 60.0
    return None


def _clamp_plan_to_duration(plan: EditPlan, duration_sec: float) -> EditPlan:
    if duration_sec <= 0:
        return plan

    if plan.trim.start_sec >= duration_sec:
        plan.trim.start_sec = 0.0
    if plan.trim.end_sec is not None:
        plan.trim.end_sec = min(plan.trim.end_sec, duration_sec)
        if plan.trim.end_sec <= plan.trim.start_sec:
            plan.trim.end_sec = None

    valid_cuts: list[TimeRange] = []
    for cut in plan.trim.cut_segments:
        s = max(0.0, min(cut.start_sec, duration_sec - 0.1))
        e = min(cut.end_sec, duration_sec)
        if e > s + 0.1:
            valid_cuts.append(TimeRange(start_sec=round(s, 2), end_sec=round(e, 2)))
    plan.trim.cut_segments = valid_cuts

    valid_retained: list[RetainedClip] = []
    for clip in plan.retained_clips:
        s = max(0.0, min(clip.start_sec, duration_sec - 0.1))
        e = min(clip.end_sec, duration_sec)
        if e > s + 0.2:
            valid_retained.append(
                RetainedClip(start_sec=round(s, 2), end_sec=round(e, 2), reason=clip.reason, emphasis=clip.emphasis)
            )
    plan.retained_clips = valid_retained

    valid_removed: list[RemovedSection] = []
    for rem in plan.removed_sections:
        s = max(0.0, min(rem.start_sec, duration_sec - 0.1))
        e = min(rem.end_sec, duration_sec)
        if e > s + 0.1:
            valid_removed.append(RemovedSection(start_sec=round(s, 2), end_sec=round(e, 2), reason=rem.reason))
    plan.removed_sections = valid_removed

    valid_emphasis: list[EmphasisMoment] = []
    for emp in plan.emphasis_moments:
        s = max(0.0, min(emp.start_sec, duration_sec - 0.2))
        e = min(emp.end_sec, duration_sec)
        if e > s + 0.2:
            valid_emphasis.append(
                EmphasisMoment(start_sec=round(s, 2), end_sec=round(e, 2), label=emp.label, effect=emp.effect)
            )
    plan.emphasis_moments = valid_emphasis

    valid_subs: list[SubtitleSegment] = []
    for seg in plan.subtitles.segments:
        s = max(0.0, min(seg.start_sec, duration_sec - 0.1))
        e = min(seg.end_sec, duration_sec)
        if e > s + 0.1:
            valid_subs.append(SubtitleSegment(start_sec=round(s, 2), end_sec=round(e, 2), text=seg.text))
    plan.subtitles.segments = valid_subs

    valid_kf: list[ReframeKeyframe] = []
    for kf in plan.smart_reframe.keyframes:
        if 0.0 <= kf.time_sec <= duration_sec:
            valid_kf.append(kf)
    plan.smart_reframe.keyframes = valid_kf

    for overlay in plan.text_overlays:
        overlay.start_sec = max(0.0, min(overlay.start_sec, max(0.0, duration_sec - 0.5)))
        overlay.end_sec = min(max(overlay.start_sec + 0.5, overlay.end_sec), duration_sec)

    # Estimate output duration
    start = plan.trim.start_sec if plan.trim.enabled else 0.0
    end = (plan.trim.end_sec or duration_sec) if plan.trim.enabled else duration_sec
    est = max(0.5, end - start)
    if plan.retained_clips:
        est = sum(c.end_sec - c.start_sec for c in plan.retained_clips)
    if plan.trim.enabled:
        for c in plan.trim.cut_segments:
            est -= max(0.0, min(c.end_sec, end) - max(c.start_sec, start))
    for rem in plan.removed_sections:
        est -= max(0.0, min(rem.end_sec, end) - max(rem.start_sec, start))
    if plan.remove_pauses.enabled and not plan.removed_sections:
        est = max(0.5, est * 0.85)
    est = round(max(0.5, est), 2)
    plan.estimated_output_duration_sec = est
    if plan.recommended_duration_sec is None:
        plan.recommended_duration_sec = est
    else:
        plan.recommended_duration_sec = round(min(duration_sec, max(0.5, plan.recommended_duration_sec)), 2)
    return plan


def _rule_based_plan(
    prompt: str,
    duration_sec: float,
    has_logo: bool,
    has_music: bool,
    analysis: VideoIntelligenceReport | None = None,
    preset_id: str | None = None,
) -> EditPlan:
    preset = EDITING_PRESETS.get(preset_id or "")
    effective_prompt = prompt.strip() or (preset.prompt_template if preset else "")
    lower = effective_prompt.lower()
    summary_parts: list[str] = []

    editing_style: str = preset.editing_style if preset else "talking_head"
    if "fast" in lower or "viral" in lower or "reels" in lower or "shorts" in lower:
        editing_style = "fast_paced"
    elif "highlight" in lower or "important moments" in lower:
        editing_style = "highlight_reel"
    elif "cinematic" in lower:
        editing_style = "cinematic"
    elif "minimal" in lower or "clean" in lower:
        editing_style = "minimal"

    # 1. Trim / cut sections
    trim = TrimAction()
    m_first = re.search(r"(?:trim|cut|remove)\s+(?:the\s+)?first\s+(\d+(?:\.\d+)?)\s*(?:s|sec|secs|seconds|m|min|minutes)?", lower)
    if m_first:
        val = float(m_first.group(1))
        if "min" in m_first.group(0):
            val *= 60
        trim.enabled = True
        trim.start_sec = round(min(val, max(0.0, duration_sec - 0.5)), 2)
        summary_parts.append(f"trim first {trim.start_sec}s")

    m_last = re.search(r"(?:trim|cut|remove)\s+(?:the\s+)?last\s+(\d+(?:\.\d+)?)\s*(?:s|sec|secs|seconds|m|min|minutes)?", lower)
    if m_last:
        val = float(m_last.group(1))
        if "min" in m_last.group(0):
            val *= 60
        trim.enabled = True
        trim.end_sec = round(max(trim.start_sec + 0.5, duration_sec - val), 2)
        summary_parts.append(f"trim last {val}s")

    for m_cut in re.finditer(
        r"(?:remove|cut|delete)\s+(?:section|part|segment|from)?\s*(\d+:\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:s|sec|secs|seconds)?)\s*(?:to|-|through)\s*(\d+:\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:s|sec|secs|seconds)?)",
        lower,
    ):
        s_val = _parse_time_token(m_cut.group(1))
        e_val = _parse_time_token(m_cut.group(2))
        if s_val is not None and e_val is not None and e_val > s_val:
            trim.enabled = True
            trim.cut_segments.append(TimeRange(start_sec=round(s_val, 2), end_sec=round(e_val, 2)))
            summary_parts.append(f"cut {s_val}s-{e_val}s")

    # 2. Remove pauses & filler words (powered by Video Intelligence when available)
    remove_pauses = RemovePausesAction()
    removed_sections: list[RemovedSection] = []
    if any(k in lower for k in ["pause", "pauses", "silence", "silences", "dead air", "gaps", "filler"]):
        remove_pauses.enabled = True
        m_min = re.search(r"(\d+(?:\.\d+)?)\s*(?:s|sec|second)", lower)
        if m_min and ("pause" in lower or "silence" in lower):
            candidate = float(m_min.group(1))
            if 0.3 <= candidate <= 5.0:
                remove_pauses.min_silence_sec = candidate
        summary_parts.append("remove long pauses")
        if analysis:
            for sil in analysis.silences:
                removed_sections.append(
                    RemovedSection(start_sec=sil.start_sec, end_sec=sil.end_sec, reason="Detected long silence")
                )
            if "filler" in lower:
                for fw in analysis.filler_words:
                    removed_sections.append(
                        RemovedSection(start_sec=fw.start_sec, end_sec=fw.end_sec, reason=f'Filler word "{fw.word}"')
                    )
                if analysis.filler_words:
                    summary_parts.append(f"cut {len(analysis.filler_words)} filler word(s)")

    # 3. Subtitles (pre-populate transcript segments if analysis has them)
    subtitles = SubtitlesAction()
    if any(k in lower for k in ["subtitle", "subtitles", "caption", "captions"]):
        subtitles.enabled = True
        if "hindi" in lower:
            subtitles.language = "hi"
        elif "spanish" in lower:
            subtitles.language = "es"
        else:
            subtitles.language = "en"
        if "top" in lower and "subtitle" in lower:
            subtitles.position = "top"
        elif "center" in lower and "subtitle" in lower:
            subtitles.position = "center"
        else:
            subtitles.position = "bottom"
        if "large" in lower or "big" in lower:
            subtitles.font_size = 38
        elif "small" in lower:
            subtitles.font_size = 22
        if analysis and analysis.transcript:
            subtitles.segments = list(analysis.transcript)
        summary_parts.append(f"add {subtitles.language} subtitles")

    # 4. Title / text overlays
    text_overlays: list[TextOverlayAction] = []
    m_title = re.search(
        r'(?:title|text overlay|overlay|heading|text)\s*(?:saying|that says|with|:)?\s*["\']([^"\']+)["\']',
        effective_prompt,
        re.IGNORECASE,
    )
    if m_title:
        txt = m_title.group(1).strip()[:120]
        pos = "center" if "center" in lower else ("bottom" if "bottom" in lower else "top")
        text_overlays.append(
            TextOverlayAction(
                kind="title",
                text=txt,
                start_sec=0.0,
                end_sec=min(4.0, max(1.0, duration_sec)),
                position=pos,
                font_size=42,
            )
        )
        summary_parts.append(f'add title "{txt}"')
    elif "add title" in lower or "add a title" in lower:
        text_overlays.append(
            TextOverlayAction(
                kind="title",
                text="EditFlow AI Studio",
                start_sec=0.0,
                end_sec=min(3.5, max(1.0, duration_sec)),
                position="top",
                font_size=40,
            )
        )
        summary_parts.append("add opening title")

    # 5. Logo overlay
    logo_overlay = LogoOverlayAction()
    if has_logo or "logo" in lower or "watermark" in lower:
        if "logo" in lower or has_logo:
            logo_overlay.enabled = True
            if "bottom-left" in lower or "bottom left" in lower:
                logo_overlay.position = "bottom-left"
            elif "bottom-right" in lower or "bottom right" in lower:
                logo_overlay.position = "bottom-right"
            elif "top-left" in lower or "top left" in lower:
                logo_overlay.position = "top-left"
            else:
                logo_overlay.position = "top-right"
            summary_parts.append(f"overlay logo ({logo_overlay.position})")

    # 6. Crop & Smart Reframe
    crop = CropAction()
    if "9:16" in lower or "vertical" in lower or "reels" in lower or "shorts" in lower or "tiktok" in lower:
        crop.aspect_ratio = "9:16"
        summary_parts.append("crop to 9:16")
    elif "1:1" in lower or "square" in lower:
        crop.aspect_ratio = "1:1"
        summary_parts.append("crop to 1:1")
    elif "16:9" in lower or "landscape" in lower or "widescreen" in lower:
        crop.aspect_ratio = "16:9"
        summary_parts.append("crop to 16:9")
    elif preset and preset.aspect_ratio in {"9:16", "16:9", "1:1", "original"}:
        crop.aspect_ratio = preset.aspect_ratio  # type: ignore[assignment]

    smart_reframe = SmartReframeConfig(
        enabled=crop.aspect_ratio in {"9:16", "1:1"},
        target_aspect_ratio=crop.aspect_ratio,
        default_focus_x_norm=analysis.face_tracking.primary_focus_x_norm if analysis else 0.5,
        default_focus_y_norm=analysis.face_tracking.primary_focus_y_norm if analysis else 0.45,
        keyframes=analysis.face_tracking.keyframes if analysis else [],
    )
    if smart_reframe.enabled and analysis and analysis.face_tracking.faces_detected_frames > 0:
        summary_parts.append("face-tracked smart reframing")

    # 7. Audio cleanup
    audio_cleanup = AudioCleanupAction()
    if any(k in lower for k in ["noise", "denoise", "clean audio", "background noise", "hiss", "hum"]):
        audio_cleanup.noise_reduction = True
        summary_parts.append("reduce background noise")
    if "normalize" in lower or "loudness" in lower or preset_id is not None:
        audio_cleanup.normalize_loudness = True
        summary_parts.append("normalize loudness")
    m_vol = re.search(r"(?:increase|boost|raise)\s+volume(?:\s+by\s+(\d+(?:\.\d+)?)\s*db)?", lower)
    if m_vol:
        audio_cleanup.volume_db = min(20.0, float(m_vol.group(1) or 4.0))
        summary_parts.append(f"boost volume +{audio_cleanup.volume_db} dB")
    m_quiet = re.search(r"(?:lower|decrease|reduce)\s+volume(?:\s+by\s+(\d+(?:\.\d+)?)\s*db)?", lower)
    if m_quiet:
        audio_cleanup.volume_db = -min(20.0, float(m_quiet.group(1) or 4.0))
        summary_parts.append(f"lower volume {audio_cleanup.volume_db} dB")

    # 8. Background music
    background_music = BackgroundMusicAction()
    if has_music or any(k in lower for k in ["background music", "bgm", "music track", "add music"]):
        if has_music or "music" in lower:
            background_music.enabled = True
            summary_parts.append("mix background music")

    # 9. Transitions
    transitions = TransitionsAction()
    if any(k in lower for k in ["transition", "transitions", "crossfade", "fade between", "dissolve"]):
        transitions.enabled = True
        if "black" in lower:
            transitions.transition_type = "fade_black"
        elif "dissolve" in lower:
            transitions.transition_type = "dissolve"
        else:
            transitions.transition_type = "crossfade"
        summary_parts.append(f"apply {transitions.transition_type} transitions")

    # 10. Retained clips & Emphasis moments from Video Intelligence
    retained_clips: list[RetainedClip] = []
    emphasis_moments: list[EmphasisMoment] = []
    if analysis:
        if editing_style == "highlight_reel" and analysis.important_moments:
            for m in analysis.important_moments[:5]:
                retained_clips.append(
                    RetainedClip(start_sec=m.start_sec, end_sec=m.end_sec, reason=m.reason, emphasis=True)
                )
            summary_parts.append(f"highlight {len(retained_clips)} key clip(s)")
        elif analysis.scenes:
            for sc in analysis.scenes[:20]:
                retained_clips.append(
                    RetainedClip(
                        start_sec=sc.start_sec,
                        end_sec=sc.end_sec,
                        reason=f"Scene {sc.scene_index + 1}",
                        emphasis=False,
                    )
                )

        if any(k in lower for k in ["emphasize", "highlight", "viral", "key moments", "zoom"]):
            for idx, m in enumerate(analysis.important_moments[:4]):
                emphasis_moments.append(
                    EmphasisMoment(
                        start_sec=m.start_sec,
                        end_sec=m.end_sec,
                        label=f"Key Moment #{idx + 1}",
                        effect="title_callout" if idx == 0 else "zoom_in",
                    )
                )

    # 11. Unsupported request detection
    unsupported: list[UnsupportedRequest] = []
    unsupported_patterns = [
        (
            r"(deepfake|face\s*swap|replace\s+my\s+face|clone\s+(?:my\s+)?voice|ai\s+avatar)",
            "Synthetic face replacement, deepfakes, and voice cloning are not supported for safety and capability reasons.",
            "Use timed subtitles, title overlays, or audio noise cleanup on the original footage.",
        ),
        (
            r"(remove\s+(?:the\s+)?(?:person|people|car|background|object)|green\s*screen|replace\s+(?:the\s+)?sky|replace\s+(?:the\s+)?background|blur\s+background)",
            "Object removal, rotoscoping, and AI background replacement are not available in this FFmpeg editing engine.",
            "Crop to 9:16, 1:1, or 16:9 to reframe the subject, or add a title/logo overlay.",
        ),
        (
            r"(3d\s+cgi|3d\s+animation|explosion|generate\s+b-?roll|create\s+new\s+video\s+scenes)",
            "Generative 3D VFX, CGI, and synthetic B-roll video generation are not supported.",
            "Use transitions (crossfade/dissolve) between trimmed segments and add text overlays.",
        ),
        (
            r"(4k\s+upscale|ai\s+upscale|super\s*resolution|color\s*grad|lut\b)",
            "AI super-resolution upscaling and custom LUT color grading are not currently supported.",
            "Crop to a target aspect ratio (9:16, 16:9, or 1:1) and apply clean audio/subtitle styling.",
        ),
    ]
    for pattern, reason, alt in unsupported_patterns:
        match = re.search(pattern, lower)
        if match:
            unsupported.append(
                UnsupportedRequest(
                    request=match.group(0),
                    reason=reason,
                    suggested_alternative=alt,
                )
            )

    summary = (
        "Plan: " + ", ".join(dict.fromkeys(summary_parts)) + "."
        if summary_parts
        else "No automatic edits matched yet — adjust the plan parameters or pick an AI preset."
    )

    plan = EditPlan(
        summary=summary,
        preset_id=preset_id,
        editing_style=editing_style,  # type: ignore[arg-type]
        retained_clips=retained_clips,
        removed_sections=removed_sections,
        emphasis_moments=emphasis_moments,
        smart_reframe=smart_reframe,
        trim=trim,
        remove_pauses=remove_pauses,
        subtitles=subtitles,
        text_overlays=text_overlays,
        logo_overlay=logo_overlay,
        crop=crop,
        audio_cleanup=audio_cleanup,
        background_music=background_music,
        transitions=transitions,
        unsupported_requests=unsupported,
    )
    return _clamp_plan_to_duration(plan, duration_sec)


def _resolve_provider() -> str:
    provider = settings.AI_PROVIDER.lower()
    if provider != "auto":
        return provider
    if settings.OPENAI_API_KEY:
        return "openai"
    if settings.ANTHROPIC_API_KEY:
        return "anthropic"
    if settings.GEMINI_API_KEY:
        return "gemini"
    return "local"


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _build_compact_intelligence_context(analysis: VideoIntelligenceReport | None) -> str:
    if not analysis:
        return ""
    compact = {
        "scenes": [s.model_dump() for s in analysis.scenes[:25]],
        "silences": [s.model_dump() for s in analysis.silences[:25]],
        "filler_words": [f.model_dump() for f in analysis.filler_words[:25]],
        "important_moments": [m.model_dump() for m in analysis.important_moments[:10]],
        "face_focus": {
            "x_norm": analysis.face_tracking.primary_focus_x_norm,
            "y_norm": analysis.face_tracking.primary_focus_y_norm,
            "detected_frames": analysis.face_tracking.faces_detected_frames,
        },
        "transcript_sample": [t.model_dump() for t in analysis.transcript[:30]],
    }
    return "\nVideo Intelligence Summary:\n" + json.dumps(compact)


def generate_edit_plan(
    prompt: str,
    duration_sec: float,
    width: int,
    height: int,
    has_logo: bool,
    has_music: bool,
    analysis: VideoIntelligenceReport | None = None,
    preset_id: str | None = None,
) -> tuple[EditPlan, str]:
    provider = _resolve_provider()
    preset = EDITING_PRESETS.get(preset_id or "")
    effective_prompt = prompt.strip() or (preset.prompt_template if preset else "")

    user_context = (
        f"Source video: {duration_sec:.2f}s, {width}x{height}. "
        f"Preset: {preset_id or 'none'}. "
        f"User uploaded logo: {has_logo}. User uploaded background music: {has_music}.\n"
        f"User editing request: {effective_prompt}"
        + _build_compact_intelligence_context(analysis)
    )

    if provider == "openai" and settings.OPENAI_API_KEY:
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                json={
                    "model": settings.OPENAI_MODEL,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_context},
                    ],
                    "temperature": 0.1,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            plan = EditPlan.model_validate(_extract_json_block(content))
            if analysis and plan.subtitles.enabled and not plan.subtitles.segments and analysis.transcript:
                plan.subtitles.segments = list(analysis.transcript)
            return _clamp_plan_to_duration(plan, duration_sec), "openai"
        except Exception:
            pass

    if provider == "anthropic" and settings.ANTHROPIC_API_KEY:
        try:
            resp = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": settings.ANTHROPIC_API_KEY,
                    "anthropic-version": "2023-06-01",
                },
                json={
                    "model": settings.ANTHROPIC_MODEL,
                    "max_tokens": 1800,
                    "system": SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": user_context}],
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            content = resp.json()["content"][0]["text"]
            plan = EditPlan.model_validate(_extract_json_block(content))
            if analysis and plan.subtitles.enabled and not plan.subtitles.segments and analysis.transcript:
                plan.subtitles.segments = list(analysis.transcript)
            return _clamp_plan_to_duration(plan, duration_sec), "anthropic"
        except Exception:
            pass

    if provider == "gemini" and settings.GEMINI_API_KEY:
        try:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{settings.GEMINI_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
            )
            resp = httpx.post(
                url,
                json={
                    "contents": [{"parts": [{"text": f"{SYSTEM_PROMPT}\n\n{user_context}"}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            content = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            plan = EditPlan.model_validate(_extract_json_block(content))
            if analysis and plan.subtitles.enabled and not plan.subtitles.segments and analysis.transcript:
                plan.subtitles.segments = list(analysis.transcript)
            return _clamp_plan_to_duration(plan, duration_sec), "gemini"
        except Exception:
            pass

    return _rule_based_plan(
        effective_prompt,
        duration_sec,
        has_logo,
        has_music,
        analysis=analysis,
        preset_id=preset_id,
    ), "local"
