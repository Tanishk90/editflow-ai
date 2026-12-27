from collections.abc import Callable
import gc
from pathlib import Path
import subprocess

from app.config import settings
from app.schemas import EditPlan, SmartReframeConfig, SubtitleSegment
from app.services.media import probe_video_file
from app.services.stt import detect_non_silent_intervals, generate_subtitles_for_video


def _escape_ffmpeg_text(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("'", "\\'")
        .replace(":", "\\:")
        .replace("%", "\\%")
        .replace("\n", " ")
    )


def _escape_ffmpeg_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _subtract_cuts(
    base_start: float,
    base_end: float,
    cuts: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    segments = [(base_start, base_end)]
    for cut_s, cut_e in sorted(cuts):
        next_segs: list[tuple[float, float]] = []
        for seg_s, seg_e in segments:
            if cut_e <= seg_s or cut_s >= seg_e:
                next_segs.append((seg_s, seg_e))
            else:
                if cut_s > seg_s + 0.05:
                    next_segs.append((seg_s, cut_s))
                if cut_e < seg_e - 0.05:
                    next_segs.append((cut_e, seg_e))
        segments = next_segs
    return [(round(s, 3), round(e, 3)) for s, e in segments if e - s >= 0.2]


def _intersect_intervals(
    a: list[tuple[float, float]],
    b: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for a_s, a_e in a:
        for b_s, b_e in b:
            s = max(a_s, b_s)
            e = min(a_e, b_e)
            if e - s >= 0.25:
                result.append((round(s, 3), round(e, 3)))
    return result


def _compute_crop_and_scale(
    src_w: int,
    src_h: int,
    aspect_ratio: str,
    focus: str,
    smart_reframe: SmartReframeConfig | None = None,
) -> tuple[str, int, int]:
    scale_flags = "bilinear" if settings.LOW_MEMORY_MODE else "lanczos"
    if aspect_ratio == "original":
        out_w = max(2, src_w - (src_w % 2))
        out_h = max(2, src_h - (src_h % 2))
        if settings.LOW_MEMORY_MODE and (out_h > settings.MAX_OUTPUT_HEIGHT or out_w > 1280):
            ratio = min(1280 / float(out_w), settings.MAX_OUTPUT_HEIGHT / float(out_h))
            out_w = max(2, int(round(out_w * ratio)))
            out_h = max(2, int(round(out_h * ratio)))
            out_w -= out_w % 2
            out_h -= out_h % 2
            return f"scale={out_w}:{out_h}:flags={scale_flags},setsar=1", out_w, out_h
        return "setsar=1", out_w, out_h

    square_dim = 720 if (settings.LOW_MEMORY_MODE and settings.MAX_OUTPUT_HEIGHT <= 720) else 1080
    ratio_map = {
        "9:16": (9, 16, 720, 1280),
        "16:9": (16, 9, 1280, 720),
        "1:1": (1, 1, square_dim, square_dim),
    }
    rw, rh, final_w, final_h = ratio_map[aspect_ratio]
    target_ratio = rw / rh
    src_ratio = src_w / src_h

    if src_ratio > target_ratio:
        crop_h = src_h
        crop_w = int(round(src_h * target_ratio))
    else:
        crop_w = src_w
        crop_h = int(round(src_w / target_ratio))

    crop_w = max(2, min(src_w, crop_w - (crop_w % 2)))
    crop_h = max(2, min(src_h, crop_h - (crop_h % 2)))

    if smart_reframe and smart_reframe.enabled and focus == "center":
        cx = int(round(smart_reframe.default_focus_x_norm * src_w))
        cy = int(round(smart_reframe.default_focus_y_norm * src_h))
        x_val = max(0, min(src_w - crop_w, cx - crop_w // 2))
        y_val = max(0, min(src_h - crop_h, cy - crop_h // 2))
        x_expr = str(x_val)
        y_expr = str(y_val)
    else:
        if focus == "left":
            x_expr = "0"
        elif focus == "right":
            x_expr = f"iw-{crop_w}"
        else:
            x_expr = f"(iw-{crop_w})/2"

        if focus == "top":
            y_expr = "0"
        elif focus == "bottom":
            y_expr = f"ih-{crop_h}"
        else:
            y_expr = f"(ih-{crop_h})/2"

    vf = f"crop={crop_w}:{crop_h}:{x_expr}:{y_expr},scale={final_w}:{final_h}:flags={scale_flags},setsar=1"
    return vf, final_w, final_h


def _format_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _write_ass_subtitles(
    segments: list[SubtitleSegment],
    out_path: Path,
    play_res_x: int,
    play_res_y: int,
    font_size: int,
    position: str,
) -> None:
    alignment = {"bottom": 2, "center": 5, "top": 8}.get(position, 2)
    margin_v = 48 if position != "center" else 0
    scaled_size = max(18, int(round(font_size * (play_res_y / 720.0))))

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {play_res_x}\n"
        f"PlayResY: {play_res_y}\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,Arial,{scaled_size},&H00FFFFFF,&H000000FF,&H00141020,&H96000000,"
        f"1,0,0,0,100,100,0,0,1,2.5,1,{alignment},36,36,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for seg in segments:
        clean_text = seg.text.replace("\n", " ").replace("{", "(").replace("}", ")")
        lines.append(
            f"Dialogue: 0,{_format_ass_time(seg.start_sec)},{_format_ass_time(seg.end_sec)},Default,,0,0,0,,{clean_text}\n"
        )
    out_path.write_text("".join(lines), encoding="utf-8")


def _position_xy(position: str, margin: int = 36) -> tuple[str, str]:
    mapping = {
        "top": ("(w-text_w)/2", str(margin)),
        "center": ("(w-text_w)/2", "(h-text_h)/2"),
        "bottom": ("(w-text_w)/2", f"h-text_h-{margin}"),
        "top-left": (str(margin), str(margin)),
        "top-right": (f"w-text_w-{margin}", str(margin)),
        "bottom-left": (str(margin), f"h-text_h-{margin}"),
        "bottom-right": (f"w-text_w-{margin}", f"h-text_h-{margin}"),
    }
    return mapping.get(position, ("(w-text_w)/2", str(margin)))


def _logo_xy(position: str, margin: int = 24) -> tuple[str, str]:
    mapping = {
        "top-left": (str(margin), str(margin)),
        "top-right": (f"W-w-{margin}", str(margin)),
        "bottom-left": (str(margin), f"H-h-{margin}"),
        "bottom-right": (f"W-w-{margin}", f"H-h-{margin}"),
    }
    return mapping.get(position, (f"W-w-{margin}", str(margin)))


def render_video_with_plan(
    source_path: Path,
    output_path: Path,
    work_dir: Path,
    plan: EditPlan,
    logo_path: Path | None = None,
    music_path: Path | None = None,
    watermarked: bool = False,
    on_progress: Callable[[int, str], None] | None = None,
) -> dict:
    def report(pct: int, step: str) -> None:
        if on_progress:
            on_progress(pct, step)

    work_dir.mkdir(parents=True, exist_ok=True)
    report(10, "Inspecting source video")
    meta = probe_video_file(source_path, max_duration_seconds=3600, max_size_bytes=5 * 1024 * 1024 * 1024)
    logs: list[str] = [
        f"Source: {meta.width}x{meta.height}, {meta.duration_seconds}s, audio={meta.has_audio}, style={plan.editing_style}"
    ]

    # Step 1: Resolve kept time intervals (trim + intelligent retained_clips + removed_sections + pause removal)
    report(20, "Computing intelligent timeline cuts")
    base_start = plan.trim.start_sec if plan.trim.enabled else 0.0
    base_end = (plan.trim.end_sec or meta.duration_seconds) if plan.trim.enabled else meta.duration_seconds
    base_end = min(base_end, meta.duration_seconds)
    if base_end <= base_start:
        base_start, base_end = 0.0, meta.duration_seconds

    cuts: list[tuple[float, float]] = []
    if plan.trim.enabled:
        cuts.extend((c.start_sec, c.end_sec) for c in plan.trim.cut_segments)
    if plan.removed_sections:
        cuts.extend((r.start_sec, r.end_sec) for r in plan.removed_sections)

    segments = _subtract_cuts(base_start, base_end, cuts)

    # Apply retained_clips filter when highlight_reel or explicit clips are specified
    if plan.retained_clips and plan.editing_style == "highlight_reel":
        retained_ranges = [(c.start_sec, min(meta.duration_seconds, c.end_sec)) for c in plan.retained_clips]
        intersected_retained = _intersect_intervals(segments, retained_ranges)
        if intersected_retained:
            segments = intersected_retained

    if plan.remove_pauses.enabled and meta.has_audio:
        non_silent = detect_non_silent_intervals(
            source_path,
            meta.duration_seconds,
            min_silence_sec=plan.remove_pauses.min_silence_sec,
            silence_threshold_db=plan.remove_pauses.silence_threshold_db,
            padding_sec=plan.remove_pauses.padding_sec,
        )
        intersected = _intersect_intervals(segments, non_silent)
        if intersected:
            segments = intersected

    # Safe fallback for empty editing plans or over-aggressive cuts
    if not segments:
        segments = [(0.0, round(meta.duration_seconds, 3))]
        logs.append("Empty segment list guarded: reverted to full source timeline")

    logs.append(f"Timeline segments ({len(segments)}): {segments}")

    # Step 2: Materialize timeline stage (cut + transitions) into stage1.mp4 unless full clip is untouched
    needs_timeline_assembly = not (
        len(segments) == 1
        and segments[0][0] <= 0.05
        and abs(segments[0][1] - meta.duration_seconds) <= 0.1
        and meta.has_audio
    )

    stage1_is_temp = False
    if not needs_timeline_assembly:
        report(38, "Skipping timeline cut stage (full clip retained)")
        stage1_path = source_path
        stage1_meta = meta
        logs.append("Timeline assembly skipped (single full segment)")
    else:
        report(35, "Cutting segments and applying transitions")
        stage1_path = work_dir / "stage1.mp4"
        stage1_is_temp = True
        filter_parts: list[str] = []
        input_args = [settings.FFMPEG_BIN, "-y", "-i", str(source_path)]

        if not meta.has_audio:
            input_args.extend(["-f", "lavfi", "-t", f"{meta.duration_seconds}", "-i", "anullsrc=r=44100:cl=stereo"])
            audio_input_idx = 1
        else:
            audio_input_idx = 0

        for idx, (s, e) in enumerate(segments):
            filter_parts.append(f"[0:v]trim=start={s}:end={e},setpts=PTS-STARTPTS[v{idx}]")
            filter_parts.append(f"[{audio_input_idx}:a]atrim=start={s}:end={e},asetpts=PTS-STARTPTS[a{idx}]")

        if len(segments) == 1:
            filter_parts.append("[v0]null[vmain]")
            filter_parts.append("[a0]anull[amain]")
        elif plan.transitions.enabled and all((e - s) > (plan.transitions.duration_sec * 2.2) for s, e in segments):
            td = plan.transitions.duration_sec
            xfade_name = {
                "crossfade": "fade",
                "fade_black": "fadeblack",
                "dissolve": "dissolve",
            }.get(plan.transitions.transition_type, "fade")

            prev_v = "v0"
            prev_a = "a0"
            cum_dur = segments[0][1] - segments[0][0]
            for idx in range(1, len(segments)):
                offset = max(0.05, round(cum_dur - td, 3))
                out_v = "vmain" if idx == len(segments) - 1 else f"vx{idx}"
                out_a = "amain" if idx == len(segments) - 1 else f"ax{idx}"
                filter_parts.append(f"[{prev_v}][v{idx}]xfade=transition={xfade_name}:duration={td}:offset={offset}[{out_v}]")
                filter_parts.append(f"[{prev_a}][a{idx}]acrossfade=d={td}[{out_a}]")
                prev_v = out_v
                prev_a = out_a
                cum_dur = offset + (segments[idx][1] - segments[idx][0])
        else:
            pairs = "".join(f"[v{i}][a{i}]" for i in range(len(segments)))
            filter_parts.append(f"{pairs}concat=n={len(segments)}:v=1:a=1[vmain][amain]")

        low_mem_args = (
            [
                "-filter_threads",
                "1",
                "-filter_complex_threads",
                "1",
                "-x264-params",
                "rc-lookahead=10:ref=1:bframes=2",
                "-max_muxing_queue_size",
                "512",
            ]
            if settings.LOW_MEMORY_MODE
            else []
        )

        cmd_stage1 = input_args + [
            "-threads",
            str(max(1, settings.FFMPEG_THREADS)),
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[vmain]",
            "-map",
            "[amain]",
            "-c:v",
            "libx264",
            "-preset",
            settings.FFMPEG_PRESET,
            "-crf",
            "22" if settings.LOW_MEMORY_MODE else "20",
            *low_mem_args,
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(stage1_path),
        ]
        proc1 = subprocess.run(cmd_stage1, capture_output=True, text=True, timeout=600)
        if proc1.returncode != 0:
            raise RuntimeError(f"Timeline assembly failed: {proc1.stderr[-500:]}")

        stage1_meta = probe_video_file(stage1_path, max_duration_seconds=3600, max_size_bytes=5 * 1024 * 1024 * 1024)

    # Step 3: Subtitles (user-edited segments or STT on stage1)
    ass_path: Path | None = None
    sub_segments: list[SubtitleSegment] = []
    if plan.subtitles.enabled:
        report(55, "Preparing timed subtitles")
        # Clamp subtitle cues against stage1 duration in case timeline was shortened
        sub_segments = [
            SubtitleSegment(
                start_sec=max(0.0, min(seg.start_sec, stage1_meta.duration_seconds - 0.1)),
                end_sec=min(seg.end_sec, stage1_meta.duration_seconds),
                text=seg.text,
            )
            for seg in plan.subtitles.segments
            if min(seg.end_sec, stage1_meta.duration_seconds) > max(0.0, min(seg.start_sec, stage1_meta.duration_seconds - 0.1)) + 0.1
        ]
        if not sub_segments:
            sub_segments = generate_subtitles_for_video(
                stage1_path,
                work_dir,
                stage1_meta.duration_seconds,
                language=plan.subtitles.language,
            )
        logs.append(f"Subtitles enabled: {len(sub_segments)} segments")

    # Step 4: Final compositing (smart reframe/crop, subtitles, emphasis moments, overlays, logo, audio cleanup, BGM, watermark)
    report(75, "Applying smart reframing, captions & audio mix")
    target_ratio = (
        plan.smart_reframe.target_aspect_ratio
        if plan.smart_reframe.enabled and plan.crop.aspect_ratio == "original"
        else plan.crop.aspect_ratio
    )
    crop_filter, out_w, out_h = _compute_crop_and_scale(
        stage1_meta.width,
        stage1_meta.height,
        target_ratio,
        plan.crop.focus,
        smart_reframe=plan.smart_reframe,
    )

    if plan.subtitles.enabled and sub_segments:
        ass_path = work_dir / "captions.ass"
        _write_ass_subtitles(
            sub_segments,
            ass_path,
            out_w,
            out_h,
            plan.subtitles.font_size,
            plan.subtitles.position,
        )

    final_inputs = [settings.FFMPEG_BIN, "-y", "-i", str(stage1_path)]
    next_input_idx = 1
    logo_idx: int | None = None
    music_idx: int | None = None

    if plan.logo_overlay.enabled and logo_path and logo_path.is_file():
        final_inputs.extend(["-i", str(logo_path)])
        logo_idx = next_input_idx
        next_input_idx += 1

    if plan.background_music.enabled and music_path and music_path.is_file():
        final_inputs.extend(["-stream_loop", "-1", "-i", str(music_path)])
        music_idx = next_input_idx
        next_input_idx += 1

    fc_parts: list[str] = []
    v_chain = [crop_filter]

    if ass_path is not None:
        v_chain.append(f"ass='{_escape_ffmpeg_path(ass_path)}'")

    # Render emphasis moment callouts / visual accents safely clamped to stage1 duration
    for emp in plan.emphasis_moments:
        es = max(0.0, min(emp.start_sec, stage1_meta.duration_seconds - 0.2))
        ee = min(emp.end_sec, stage1_meta.duration_seconds)
        if ee <= es + 0.15:
            continue
        if emp.effect in {"title_callout", "highlight_caption"}:
            escaped_lbl = _escape_ffmpeg_text(emp.label)
            v_chain.append(
                f"drawtext=text='{escaped_lbl}':fontsize=26:fontcolor=white:"
                f"x=32:y=32:box=1:boxcolor=0x7c3aed@0.85:boxborderw=10:"
                f"enable='between(t,{es},{ee})'"
            )
        else:
            # Subtle top purple accent bar for zoom_in / highlight emphasis
            v_chain.append(f"drawbox=x=0:y=0:w=iw:h=8:color=0x7c3aed@0.9:t=fill:enable='between(t,{es},{ee})'")

    for overlay in plan.text_overlays:
        tx, ty = _position_xy(overlay.position)
        escaped = _escape_ffmpeg_text(overlay.text)
        fsize = max(16, int(round(overlay.font_size * (out_h / 720.0))))
        v_chain.append(
            f"drawtext=text='{escaped}':fontsize={fsize}:fontcolor={overlay.color}:"
            f"x={tx}:y={ty}:box=1:boxcolor=black@0.5:boxborderw=10:"
            f"enable='between(t,{overlay.start_sec},{overlay.end_sec})'"
        )

    if watermarked:
        wm_text = _escape_ffmpeg_text("EditFlow AI Free Preview")
        v_chain.append(
            f"drawtext=text='{wm_text}':fontsize=24:fontcolor=white@0.75:"
            f"x=w-text_w-24:y=h-text_h-24:box=1:boxcolor=0x7c3aed@0.55:boxborderw=8"
        )

    v_label = "v_styled"
    fc_parts.append(f"[0:v]{','.join(v_chain)}[{v_label}]")

    if logo_idx is not None:
        logo_w = max(32, int(round(out_w * plan.logo_overlay.scale)))
        logo_w = logo_w - (logo_w % 2)
        lx, ly = _logo_xy(plan.logo_overlay.position)
        fc_parts.append(
            f"[{logo_idx}:v]scale={logo_w}:-1,format=rgba,"
            f"colorchannelmixer=aa={plan.logo_overlay.opacity}[logo_rgba]"
        )
        fc_parts.append(f"[{v_label}][logo_rgba]overlay={lx}:{ly}[vout]")
        final_v_map = "[vout]"
    else:
        final_v_map = f"[{v_label}]"

    # Audio chain
    a_chain: list[str] = []
    if plan.audio_cleanup.noise_reduction:
        a_chain.append("highpass=f=80,afftdn=nf=-25")
    if abs(plan.audio_cleanup.volume_db) > 0.05:
        a_chain.append(f"volume={plan.audio_cleanup.volume_db}dB")
    if plan.audio_cleanup.normalize_loudness:
        a_chain.append("loudnorm")
    if plan.background_music.enabled and music_idx is not None and abs(plan.background_music.original_volume - 1.0) > 0.02:
        a_chain.append(f"volume={plan.background_music.original_volume}")

    if not a_chain:
        a_chain.append("anull")

    fc_parts.append(f"[0:a]{','.join(a_chain)}[a_voice]")

    if music_idx is not None:
        fc_parts.append(f"[{music_idx}:a]volume={plan.background_music.music_volume}[a_bgm]")
        fc_parts.append("[a_voice][a_bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]")
        final_a_map = "[aout]"
    else:
        final_a_map = "[a_voice]"

    final_low_mem_args = (
        [
            "-filter_threads",
            "1",
            "-filter_complex_threads",
            "1",
            "-x264-params",
            "rc-lookahead=10:ref=1:bframes=2",
            "-max_muxing_queue_size",
            "512",
        ]
        if settings.LOW_MEMORY_MODE
        else []
    )
    final_preset = settings.FFMPEG_PRESET if settings.LOW_MEMORY_MODE else "medium"
    cmd_final = final_inputs + [
        "-threads",
        str(max(1, settings.FFMPEG_THREADS)),
        "-filter_complex",
        ";".join(fc_parts),
        "-map",
        final_v_map,
        "-map",
        final_a_map,
        "-c:v",
        "libx264",
        "-preset",
        final_preset,
        "-crf",
        "23" if settings.LOW_MEMORY_MODE else "21",
        *final_low_mem_args,
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "128k" if settings.LOW_MEMORY_MODE else "192k",
        str(output_path),
    ]
    proc2 = subprocess.run(cmd_final, capture_output=True, text=True, timeout=900)
    if stage1_is_temp and stage1_path.is_file():
        stage1_path.unlink(missing_ok=True)
    if proc2.returncode != 0:
        raise RuntimeError(f"Final FFmpeg render failed: {proc2.stderr[-600:]}")

    out_meta = probe_video_file(output_path, max_duration_seconds=3600, max_size_bytes=5 * 1024 * 1024 * 1024)
    report(95, "Finalizing output upload")
    logs.append(f"Output: {out_meta.width}x{out_meta.height}, {out_meta.duration_seconds}s, {out_meta.size_bytes} bytes")
    gc.collect()
    return {
        "output_duration_seconds": out_meta.duration_seconds,
        "output_size_bytes": out_meta.size_bytes,
        "width": out_meta.width,
        "height": out_meta.height,
        "logs": "\n".join(logs),
    }
