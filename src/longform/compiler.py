"""Deterministic Blueprint-to-Script Compiler for 16:9 Long-Form Videos.

Supports two modes cleanly in a unified slide/beat schema:
1. "compilation" — Multi-problem challenge / review video built from Shorts-compatible blueprints.
2. "lecture"     — Deep-dive single-topic grammar/syntax lecture with concept, comparison,
                   example, embedded quiz, and summary slides.

Every major section / question emits `chapter_title` so the timeline builder can
automatically compute exact YouTube Chapter timestamps (00:00 ...).
"""

import textwrap
from typing import Any, Dict, List

from src.hook_templates import get_level_meta
from src.script_compiler import split_sentence_for_display


_CIRCLED_NUMS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def format_question_label(idx: int) -> str:
    """Format 1-based question index as '問①', '問②', ... (standard channel convention)."""
    if 1 <= idx <= len(_CIRCLED_NUMS):
        return f"問{_CIRCLED_NUMS[idx - 1]}"
    return f"問{idx}"


def _wrap_ja_lines(text: str, width: int = 24) -> List[List[str]]:
    wrapped = textwrap.wrap(text.strip(), width=width)
    return [
        [ln, "yellow" if i == len(wrapped) - 1 else "white"]
        for i, ln in enumerate(wrapped)
    ]


def compile_compilation_blueprint(bp: Dict[str, Any]) -> Dict[str, Any]:
    """Compile a multi-question compilation blueprint into a full 16:9 long-form script.

    Schema:
    {
      "mode": "compilation",
      "title": "難関大・英文解釈 5問チャレンジ",
      "subtitle": "5秒で見抜く構文の急所",
      "level": "high",
      "countdown_sec": 5,           # 0 to skip countdown (listening/review mode)
      "intro_narration": "...",     # optional
      "outro_narration": "...",     # optional
      "problems": [ ...Shorts-compatible blueprint dicts... ]
    }
    """
    title = bp.get("title", "英文解釈 徹底演習").strip()
    subtitle = bp.get("subtitle", "本質から見抜くリーディング講義").strip()
    level = bp.get("level", "high")
    level_meta = get_level_meta(level)
    countdown_sec = float(bp.get("countdown_sec", 5.0))
    problems: List[Dict[str, Any]] = bp.get("problems") or []
    total_q = len(problems)

    beats: List[Dict[str, Any]] = []
    beat_id = 1
    show_title_cover = bool(bp.get("show_title_cover", False))

    # 1. Optional Opening Title Cover (default: False so 0:00 immediately shows 問①)
    if show_title_cover or not problems:
        intro_narration = bp.get("intro_narration") or (
            f"突然ですが、{level_meta['short_label']}の厳選{total_q}問、制限時間内に見抜けますか？"
            "さっそく問①から挑戦しましょう。"
        )
        beats.append({
            "beat_id": beat_id,
            "type": "title_cover",
            "layout": "title_cover",
            "chapter_title": "オープニング",
            "narration": intro_narration,
            "english_audio": None,
            "badge_text": f"{level_meta['short_label']}  /  全{total_q}問",
            "title_text": title,
            "subtitle_text": subtitle,
            "meta_line": f"MONOCHROME ENGLISH LECTURE  •  {total_q} QUESTIONS",
            "sound_effect": "hook",
            "progress_label": "INTRO",
            "reveal_effect": "none",
        })
        beat_id += 1

    takeaways: List[Dict[str, str]] = []

    # 2. Loop through each problem
    for q_idx, prob in enumerate(problems, start=1):
        sentence = prob["sentence"].strip()
        p_level = prob.get("level", level)
        p_level_meta = get_level_meta(p_level)
        q_format = prob.get("question_format", "translation")
        choices = prob.get("choices") or []
        natural_tr = prob.get("natural_translation", "").strip()
        core_phrase = prob.get("core_phrase", "").strip()
        core_meaning = prob.get("core_meaning", "").strip()
        en_read_text = (
            prob.get("english_audio_override")
            or sentence.replace("(　)", " ... ").replace("( )", " ... ").replace("()", " ... ")
        )
        display_chunks = prob.get("display_chunks") or split_sentence_for_display(sentence, max_chars_per_line=38)

        q_label = format_question_label(q_idx)
        progress_label = f"{q_label} / 全{total_q}問"
        chapter_label = f"{q_label}：{core_phrase or sentence[:28]}"

        # 2a. Chapter Divider Card (skip for 問① when starting directly at 0:00)
        immediate_first_q = (q_idx == 1 and not show_title_cover)
        if not immediate_first_q:
            beats.append({
                "beat_id": beat_id,
                "type": "chapter_card",
                "layout": "chapter_card",
                "chapter_title": chapter_label,
                "narration": f"{q_label}です。",
                "english_audio": None,
                "chapter_num": q_label,
                "title_text": q_label,
                "subtitle_text": f"{p_level_meta['label_ja']}  ｜  {'4択クイズ' if choices else '英文解釈'}",
                "sound_effect": "target",
                "progress_label": progress_label,
                "reveal_effect": "none",
            })
            beat_id += 1

        # 2b. Optional brief intro hook spoken over the 0:00 問① question screen
        if immediate_first_q and bp.get("intro_narration"):
            beats.append({
                "beat_id": beat_id,
                "type": "question",
                "layout": "question",
                "chapter_title": chapter_label,
                "narration": bp["intro_narration"].strip(),
                "english_audio": None,
                "badge_text": f"{q_label}  /  {p_level_meta['short_label']}",
                "sentence": sentence,
                "main_lines": display_chunks,
                "choices": choices,
                "sub_text": "空欄に入る最も適切な選択肢を選ぼう" if choices else "音声を聴きながら構文の骨格を掴もう",
                "sound_effect": "hook",
                "progress_label": progress_label,
                "reveal_effect": "none",
            })
            beat_id += 1

        # 2c. Question Presentation + English Audio
        q_beat: Dict[str, Any] = {
            "beat_id": beat_id,
            "type": "question",
            "layout": "question",
            "narration": None,
            "english_audio": en_read_text,
            "badge_text": f"{q_label}  /  {p_level_meta['short_label']}",
            "sentence": sentence,
            "main_lines": display_chunks,
            "choices": choices,
            "sub_text": "空欄に入る最も適切な選択肢を選ぼう" if choices else "音声を聴きながら構文の骨格を掴もう",
            "sound_effect": "rule",
            "progress_label": progress_label,
            "reveal_effect": "none",
        }
        if immediate_first_q and not bp.get("intro_narration"):
            q_beat["chapter_title"] = chapter_label
        beats.append(q_beat)
        beat_id += 1

        # 2c. Optional Think Time Countdown
        if countdown_sec > 0:
            beats.append({
                "beat_id": beat_id,
                "type": "countdown",
                "layout": "countdown",
                "narration": None,
                "english_audio": None,
                "fixed_duration": countdown_sec,
                "badge_text": f"THINK TIME ({int(countdown_sec)}s)",
                "sentence": sentence,
                "main_lines": display_chunks,
                "choices": choices,
                "sub_text": f"{int(countdown_sec)}秒で答えを決めよう" if choices else f"{int(countdown_sec)}秒で日本語に訳してみよう",
                "sound_effect": "timer_5s" if countdown_sec >= 4.5 else "rule",
                "progress_label": progress_label,
                "reveal_effect": "none",
            })
            beat_id += 1

        # 2d. Explanation Beats (2-column 16:9 layout: Left = English context, Right = Point card)
        explanations = prob.get("explanations") or []
        default_sfx = ["debunk", "highlight", "insight"]
        for e_idx, exp in enumerate(explanations):
            beats.append({
                "beat_id": beat_id,
                "type": "explanation",
                "layout": "split_explanation",
                "narration": exp["narration"].strip(),
                "english_audio": None,
                "badge_text": exp.get("badge", f"POINT {e_idx + 1:02d}"),
                "stamp_text": exp.get("stamp", ""),
                "sentence": sentence,
                "focus_phrase": exp.get("focus_phrase", ""),
                "main_lines": exp.get("main_lines", []),
                "sub_text": exp.get("sub_text", ""),
                "sound_effect": exp.get("sfx") or default_sfx[e_idx % len(default_sfx)],
                "progress_label": progress_label,
                "reveal_effect": "frosted_glass" if exp.get("reveal_effect") != "none" else "none",
                "reveal_start_idx": exp.get("reveal_start_idx", 1 if len(exp.get("main_lines", [])) >= 2 else 0),
            })
            beat_id += 1

        # 2e. Answer & Natural Translation Slide
        answer_label = prob.get("answer_label", "").strip()
        beats.append({
            "beat_id": beat_id,
            "type": "answer",
            "layout": "answer",
            "narration": prob.get("answer_narration") or f"正解は、{natural_tr}、となります。",
            "english_audio": None,
            "badge_text": f"{q_label} / 解答",
            "stamp_text": answer_label or "正解・完全訳",
            "sentence": sentence,
            "natural_translation": natural_tr,
            "core_phrase": core_phrase,
            "core_meaning": core_meaning,
            "sub_text": prob.get("translation_sub_text", "構文の骨格から自然な日本語へ"),
            "sound_effect": "fanfare",
            "progress_label": progress_label,
            "reveal_effect": "frosted_glass",
        })
        beat_id += 1

        if core_phrase or natural_tr:
            takeaways.append({
                "label": q_label,
                "phrase": core_phrase or sentence[:36],
                "meaning": core_meaning or natural_tr[:28],
            })

    # 3. Summary Recap Slide
    if takeaways:
        beats.append({
            "beat_id": beat_id,
            "type": "summary",
            "layout": "summary",
            "chapter_title": "今日の総まとめ",
            "narration": bp.get("summary_narration") or (
                f"最後に、今日学んだ{len(takeaways)}つの核心ポイントを一覧で復習しましょう。"
                "画面を止めて、英語から意味が瞬時に浮かぶか確認してみてください。"
            ),
            "english_audio": None,
            "badge_text": "KEY TAKEAWAYS",
            "title_text": f"本日の総まとめ（全{len(takeaways)}ポイント）",
            "items": takeaways[:8],
            "sound_effect": "insight",
            "progress_label": "SUMMARY",
            "reveal_effect": "none",
        })
        beat_id += 1

    # 4. Outro CTA Slide
    beats.append({
        "beat_id": beat_id,
        "type": "outro",
        "layout": "outro",
        "narration": bp.get("outro_narration") or (
            "お疲れさまでした。何問正解できたか、ぜひコメント欄で教えてください。"
            "高評価とチャンネル登録をして、次回の講義も一緒に鍛えていきましょう。"
        ),
        "english_audio": None,
        "badge_text": "THANK YOU FOR WATCHING",
        "title_text": "何問正解できましたか？",
        "subtitle_text": "コメント欄で結果を教えてください ／ 高評価・チャンネル登録で復習",
        "sound_effect": "success",
        "progress_label": "OUTRO",
        "reveal_effect": "none",
    })

    compiled = {
        "mode": "compilation",
        "title": title,
        "subtitle": subtitle,
        "level": level,
        "problem_count": total_q,
        "problems": problems,
        "takeaways": takeaways,
        "beats": beats,
        "scenes": beats,
    }
    for opt_key in ("custom_title", "bgm_file", "voicevox_speaker_id", "thumbnail_headline", "thumbnail_sub", "thumbnail_sample_en"):
        if bp.get(opt_key) not in (None, ""):
            compiled[opt_key] = bp[opt_key]
    return compiled


def compile_lecture_blueprint(bp: Dict[str, Any]) -> Dict[str, Any]:
    """Compile a single-topic deep-dive lecture blueprint into a full 16:9 script.

    Schema:
    {
      "mode": "lecture",
      "title": "倒置構文を10分で完全攻略",
      "subtitle": "なぜ英語は語順をひっくり返すのか？",
      "level": "high",
      "intro_narration": "...",
      "sections": [
        {
          "chapter_title": "倒置の本質とは？",
          "chapter_narration": "まずは第1章、倒置の本質から見ていきましょう。",
          "slides": [
            {
              "layout": "concept",        # concept | comparison | example | question | countdown | split_explanation | answer | summary
              "badge": "CORE RULE",
              "title": "強調したい要素を文頭に出す",
              "bullets": ["...", "..."],
              "callout": "否定語が文頭 → 疑問文の語順（V + S）",
              "narration": "..."
            },
            {
              "layout": "comparison",
              "badge": "VS COMPARISON",
              "title": "よくある誤訳 vs 本質の理解",
              "left_title": "NG 誤訳パターン",
              "left_lines": ["..."],
              "right_title": "OK 正しい見抜き方",
              "right_lines": ["..."],
              "narration": "..."
            },
            {
              "layout": "example",
              "badge": "EXAMPLE 01",
              "sentence": "Never have I seen such a view.",
              "translation": "これほどの景色は見たことがない。",
              "english_audio": "Never have I seen such a view.",
              "note": "Never が文頭に出たため have + I の倒置が発生",
              "narration": "例文を見てみましょう。Neverが文頭に出ることで..."
            }
          ]
        }
      ],
      "summary_items": [{"label": "01", "phrase": "...", "meaning": "..."}],
      "outro_narration": "..."
    }
    """
    title = bp.get("title", "英文法・構文 完全解説講義").strip()
    subtitle = bp.get("subtitle", "本質から体系的に理解する").strip()
    level = bp.get("level", "high")
    level_meta = get_level_meta(level)
    sections: List[Dict[str, Any]] = bp.get("sections") or []
    total_ch = len(sections)

    beats: List[Dict[str, Any]] = []
    beat_id = 1

    # Detect whether Chapter 1 begins directly with a `question` slide.
    # Channel standard: when Chapter 1 starts with a question (and show_title_cover is not forced),
    # present the question immediately at 00:00 (no title_cover / chapter_card delay).
    first_sec_slides = (sections[0].get("slides") or []) if sections else []
    starts_with_question = (
        bool(first_sec_slides)
        and (first_sec_slides[0].get("layout") == "question")
        and not bool(bp.get("show_title_cover", False))
    )

    # 1. Opening Title Cover — only when NOT starting directly with a question at 00:00
    if not starts_with_question:
        intro_narration = bp.get("intro_narration") or (
            "突然ですが、この英文を正確に訳せますか？さっそく問題から見ていきましょう。"
        )
        beats.append({
            "beat_id": beat_id,
            "type": "title_cover",
            "layout": "title_cover",
            "chapter_title": "オープニング",
            "narration": intro_narration,
            "english_audio": None,
            "badge_text": f"{level_meta['short_label']}  /  徹底解説講義",
            "title_text": title,
            "subtitle_text": subtitle,
            "meta_line": f"MONOCHROME ENGLISH LECTURE  •  {total_ch} CHAPTERS",
            "sound_effect": "hook",
            "progress_label": "INTRO",
            "reveal_effect": "none",
        })
        beat_id += 1

    # 2. Sections (Chapters)
    for ch_idx, sec in enumerate(sections, start=1):
        ch_title = sec.get("chapter_title", format_question_label(ch_idx)).strip()
        sec_slides = sec.get("slides") or []
        has_question = any(sl.get("layout") == "question" for sl in sec_slides)
        q_label = format_question_label(ch_idx)
        progress_label = f"{q_label} / 全{total_ch}問" if has_question else f"CH {ch_idx:02d} / {total_ch:02d}"
        skip_first_card = (ch_idx == 1 and starts_with_question)

        # Chapter Divider Card (skipped for Chapter 1 when 00:00 opens directly on 問①)
        if not skip_first_card:
            beats.append({
                "beat_id": beat_id,
                "type": "chapter_card",
                "layout": "chapter_card",
                "chapter_title": ch_title if ch_title.startswith("問") else f"{ch_idx}. {ch_title}",
                "narration": sec.get("chapter_narration") or f"{q_label}、{ch_title}。",
                "english_audio": None,
                "chapter_num": q_label if has_question else f"CHAPTER {ch_idx:02d}",
                "title_text": ch_title,
                "subtitle_text": sec.get("chapter_subtitle", subtitle),
                "sound_effect": "target",
                "progress_label": progress_label,
                "reveal_effect": "none",
            })
            beat_id += 1

        for s_idx, slide in enumerate(sec_slides):
            layout = slide.get("layout", "concept")
            sfx = slide.get("sfx") or ("highlight" if layout in ("concept", "comparison") else "insight")

            # If 00:00 opens directly on 問① and a short intro_narration is provided,
            # speak the intro hook OVER the 問① question screen before the English audio!
            is_opening_q = (skip_first_card and s_idx == 0 and layout == "question")
            opening_ch_title = ch_title if ch_title.startswith("問") else f"{ch_idx}. {ch_title}"
            if is_opening_q and bp.get("intro_narration"):
                beats.append({
                    "beat_id": beat_id,
                    "type": "question",
                    "layout": "question",
                    "chapter_title": opening_ch_title,
                    "narration": bp["intro_narration"].strip(),
                    "english_audio": None,
                    "fixed_duration": None,
                    "badge_text": slide.get("badge", f"{q_label} / 5秒チャレンジ"),
                    "title_text": slide.get("title", ""),
                    "subtitle_text": slide.get("subtitle", ""),
                    "sentence": slide.get("sentence", ""),
                    "choices": slide.get("choices") or [],
                    "main_lines": slide.get("main_lines") or [],
                    "sub_text": slide.get("sub_text", ""),
                    "sound_effect": "hook",
                    "progress_label": progress_label,
                    "reveal_effect": "none",
                })
                beat_id += 1

            # If an example slide has both english_audio and narration, split into 2 seamless beats
            # so the viewer hears the English pronunciation first and then the Japanese explanation!
            if layout == "example" and slide.get("english_audio") and slide.get("narration"):
                beats.append({
                    "beat_id": beat_id,
                    "type": "example_audio",
                    "layout": "example",
                    "narration": None,
                    "english_audio": slide["english_audio"].strip(),
                    "badge_text": slide.get("badge", f"EXAMPLE {s_idx + 1:02d}"),
                    "title_text": slide.get("title", ""),
                    "sentence": slide.get("sentence", slide["english_audio"]).strip(),
                    "translation": slide.get("translation", ""),
                    "note": slide.get("note", ""),
                    "focus_phrase": slide.get("focus_phrase", ""),
                    "sound_effect": "rule",
                    "progress_label": progress_label,
                    "reveal_effect": "none",
                })
                beat_id += 1

                beats.append({
                    "beat_id": beat_id,
                    "type": "example_explain",
                    "layout": "example",
                    "narration": slide["narration"].strip(),
                    "english_audio": None,
                    "badge_text": slide.get("badge", f"EXAMPLE {s_idx + 1:02d}"),
                    "title_text": slide.get("title", ""),
                    "sentence": slide.get("sentence", slide["english_audio"]).strip(),
                    "translation": slide.get("translation", ""),
                    "note": slide.get("note", ""),
                    "focus_phrase": slide.get("focus_phrase", ""),
                    "sound_effect": "highlight",
                    "progress_label": progress_label,
                    "reveal_effect": "frosted_glass" if slide.get("reveal_effect") != "none" else "none",
                })
                beat_id += 1
                continue

            beat_obj: Dict[str, Any] = {
                "beat_id": beat_id,
                "type": layout,
                "layout": layout,
                "narration": slide.get("narration").strip() if slide.get("narration") else None,
                "english_audio": slide.get("english_audio").strip() if slide.get("english_audio") else None,
                "fixed_duration": slide.get("fixed_duration"),
                "badge_text": slide.get("badge", f"{q_label}" if has_question else f"SECTION {ch_idx:02d}"),
                "title_text": slide.get("title", ""),
                "subtitle_text": slide.get("subtitle", ""),
                "bullets": slide.get("bullets") or [],
                "callout": slide.get("callout", ""),
                "left_title": slide.get("left_title", ""),
                "left_lines": slide.get("left_lines") or [],
                "right_title": slide.get("right_title", ""),
                "right_lines": slide.get("right_lines") or [],
                "sentence": slide.get("sentence", ""),
                "translation": slide.get("translation", ""),
                "natural_translation": slide.get("translation", ""),
                "note": slide.get("note", ""),
                "focus_phrase": slide.get("focus_phrase", ""),
                "core_phrase": slide.get("core_phrase", ""),
                "core_meaning": slide.get("core_meaning", ""),
                "choices": slide.get("choices") or [],
                "main_lines": slide.get("main_lines") or [],
                "sub_text": slide.get("sub_text", ""),
                "stamp_text": slide.get("stamp", ""),
                "items": slide.get("items") or [],
                "sound_effect": sfx,
                "progress_label": progress_label,
                "reveal_effect": slide.get("reveal_effect", "none"),
            }
            if is_opening_q and not bp.get("intro_narration"):
                beat_obj["chapter_title"] = opening_ch_title
            beats.append(beat_obj)
            beat_id += 1

    # 3. Summary Slide (if provided)
    summary_items = bp.get("summary_items") or []
    if summary_items:
        beats.append({
            "beat_id": beat_id,
            "type": "summary",
            "layout": "summary",
            "chapter_title": "今日のまとめ",
            "narration": bp.get("summary_narration") or "最後に、今回の講義の重要ポイントを整理しましょう。",
            "english_audio": None,
            "badge_text": "KEY TAKEAWAYS",
            "title_text": "本日のまとめ",
            "items": summary_items[:8],
            "sound_effect": "insight",
            "progress_label": "SUMMARY",
            "reveal_effect": "none",
        })
        beat_id += 1

    # 4. Outro CTA Slide
    beats.append({
        "beat_id": beat_id,
        "type": "outro",
        "layout": "outro",
        "narration": bp.get("outro_narration") or (
            "最後までご視聴いただきありがとうございました。"
            "分かりやすかったら高評価とチャンネル登録をお願いします。"
        ),
        "english_audio": None,
        "badge_text": "THANK YOU FOR WATCHING",
        "title_text": "ご視聴ありがとうございました",
        "subtitle_text": "復習用に高評価・保存 ／ チャンネル登録で次回の講義へ",
        "sound_effect": "success",
        "progress_label": "OUTRO",
        "reveal_effect": "none",
    })

    compiled = {
        "mode": "lecture",
        "title": title,
        "subtitle": subtitle,
        "level": level,
        "sections": sections,
        "takeaways": summary_items,
        "beats": beats,
        "scenes": beats,
    }
    for opt_key in ("custom_title", "bgm_file", "voicevox_speaker_id", "thumbnail_headline", "thumbnail_sub", "thumbnail_sample_en"):
        if bp.get(opt_key) not in (None, ""):
            compiled[opt_key] = bp[opt_key]
    return compiled


def compile_longform_blueprint(bp: Dict[str, Any]) -> Dict[str, Any]:
    """Dispatch long-form blueprint compilation by mode ('compilation' or 'lecture')."""
    mode = (bp.get("mode") or "").strip().lower()
    if not mode:
        mode = "lecture" if bp.get("sections") else "compilation"

    if mode == "lecture":
        return compile_lecture_blueprint(bp)
    if mode == "compilation":
        return compile_compilation_blueprint(bp)
    raise ValueError(f"Unsupported longform mode: {mode!r} (expected 'compilation' or 'lecture')")
