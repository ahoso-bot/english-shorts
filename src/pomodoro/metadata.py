"""YouTube Metadata, Chapters, and Study Check-in Comment Generator for Pomodoro Videos.

Designed for both high CTR and YouTube's Inauthentic/Repetitious Content policy compliance:
- Generates varied, scene- and benefit-driven titles instead of rigid copy-paste numbering.
- Produces unique episode-specific opening hooks, study tips, featured quote callouts,
  soundscape labels, and rotating community check-in comments.
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.pomodoro.audio_builder import NowPlayingSlot
from src.pomodoro.planner import PomodoroPlan

logger = logging.getLogger(__name__)

AMBIENT_LABELS_JA: Dict[str, str] = {
    "rain": "雨音",
    "campfire": "焚き火",
    "waves": "波音",
    "waterfall": "滝の音",
    "pink": "ピンクノイズ",
    "white": "ホワイトノイズ",
    "nature": "自然音",
}

# Distinct title templates per theme (keeps <= 100 chars, avoids repetitive "#01 ..." boilerplate)
TITLE_TEMPLATES_BY_THEME: Dict[str, List[str]] = {
    "editorial_light": [
        "【朝活{dur_label}】{ambient}×静かなピアノで英単語{word_count}語を定着｜{cadence} ポモドーロ{range_part}",
        "朝の脳を目覚めさせる英語勉強BGM {dur_label}｜3秒想起で覚える{vocab_label}{range_part}",
        "【出勤・登校前の{dur_label}】雑念を消す朝ポモドーロ＆英語名言休憩｜{cadence}{range_part}",
        "爽やかな朝の自習室 {dur_label}｜{ambient}とバイノーラルで英単語{word_count}語をながら暗記{range_part}",
        "【1日のスタートに】英語力が伸びる朝活ポモドーロ {dur_label}｜{cadence}{range_part}",
        "静かな朝の英語ルーティン {dur_label}｜3秒テスト式単語カード×名言休憩{range_part}",
    ],
    "midnight_dark": [
        "【深夜の自習室{dur_label}】{ambient}×アンビエントで英単語{word_count}語をながら暗記｜{cadence}{range_part}",
        "夜の集中スイッチON｜α波バイノーラル×{dur_label}ポモドーロ＆英語格言{range_part}",
        "【寝る前の追い込み{dur_label}】静寂と{ambient}の深夜英語勉強BGM｜{cadence}{range_part}",
        "深夜に一気に仕上げる{dur_label}｜{vocab_label} {word_count}語×3語フラッシュ復習{range_part}",
        "【誰にも邪魔されない夜】没入ポモドーロ {dur_label}｜{ambient}＋英語の名言{range_part}",
        "夜の記憶定着ポモドーロ {dur_label}｜{cadence}で英単語{word_count}語を完全攻略{range_part}",
    ],
    "sepia_press": [
        "【受験・資格の本気{dur_label}】{cadence}で英単語{word_count}語を仕上げる書斎BGM{range_part}",
        "長文読解・過去問演習に｜{cadence}ポモドーロ×{ambient}アンビエント {dur_label}{range_part}",
        "【深い集中モード】{dur_label}ぶっ通し英語勉強タイマー｜{vocab_label}{range_part}",
        "書斎で学ぶ{dur_label}ポモドーロ｜{ambient}×3秒アクティブ想起＆英語名言{range_part}",
        "【試験直前・追い込み用】{cadence} 没入英語勉強BGM {dur_label}{range_part}",
        "思考が深まるアンティーク書斎 {dur_label}｜英単語{word_count}語×α波/θ波サウンド{range_part}",
    ],
}

OPENING_HOOKS_BY_THEME: Dict[str, List[str]] = {
    "editorial_light": [
        "朝のクリアな頭で英語を定着させるための{dur_label}ポモドーロ自習室です。{ambient}と穏やかなピアノに包まれながら、{cadence}のリズムで無理なく集中モードへ入れます。",
        "1日の始まりを最高の学習習慣に。{vocab_label}{range_part}を1分ごとに静かに表示するので、作業の合間にふと画面を見るだけで語彙力が積み上がります。",
        "出勤前・登校前の{dur_label}を最大限に活かす朝活向けセッション。集中パートと英語名言の休憩パートでメリハリをつけて一気に仕上げましょう。",
    ],
    "midnight_dark": [
        "静かな夜に深く没入するための{dur_label}ポモドーロBGMです。{ambient}の環境音と落ち着いたアンビエントで、雑念をそっと手放しながら英語学習に集中できます。",
        "記憶が定着しやすい夜の時間帯に、{vocab_label}{range_part}の計{word_count}語をながら暗記。休憩のラスト18秒には直前セッションの3語フラッシュ復習も収録しています。",
        "深夜のデスクワーク・受験勉強・TOEIC対策に。目に優しいダークトーンの画面設計で、長時間の自習でも疲れにくい{cadence}セッションです。",
    ],
    "sepia_press": [
        "長文読解・過去問演習・資格試験対策など、深い思考が求められる勉強に最適な{cadence}のロング・ポモドーロです。",
        "落ち着いた書斎トーンの画面と{ambient}のサウンドスケープで、{dur_label}の本格的な自習環境を再現。{vocab_label}{range_part}を着実に定着させます。",
        "「25分だと集中が切れる」という方のための{cadence}構成。しっかり潜って、休憩パートでは英語の名言と語彙解説で心地よくリフレッシュできます。",
    ],
}

STUDY_TIPS: List[str] = [
    "💡 今日の集中Tips：単語カードが表示された最初の3秒間は日本語訳が隠れています。訳が出る前に頭の中で意味を思い出す「アクティブ・リコール」で記憶定着率が大きく高まります。",
    "💡 今日の集中Tips：休憩の5〜10分はスマホを見ず、遠くを眺めたり軽く肩を回したりすると脳の疲労がリセットされ、次のセットの集中力が落ちにくくなります。",
    "💡 今日の集中Tips：休憩パートのラスト18秒に「QUICK REVIEW（直前3語復習）」が入っています。これを見るだけでもエビングハウスの忘却対策になります。",
    "💡 今日の集中Tips：開始前に「この1セットで何ページ進めるか」を1行だけメモ（またはコメント欄に宣言）しておくと、開始3分の迷いがゼロになります。",
    "💡 今日の集中Tips：イヤホンまたはヘッドホンを使うと、集中パートのα波（10Hz）と休憩パートのθ波（6Hz）のバイノーラルビートがより自然に機能します。",
    "💡 今日の集中Tips：知らなかった単語が画面に出たら、手元のメモに1語だけ書き出しておくと、動画終了後に自分だけの弱点リストが完成します。",
]

PINNED_COMMENTS: List[str] = [
    "✍️ 【自習室チェックイン】今日の英語勉強の目標をコメント欄に書いてスタートしよう！\n終わったら自分のコメントに「完了！」と返信して達成感を残してください。",
    "🔥 【今日の宣言】この動画で何を進めますか？（例：単語帳50語／長文2題／過去問1年分）\n書き込んでからスタートすると最後まで完走しやすくなります！",
    "💬 【休憩タイムアンケート】今回の動画で一番響いた英語の名言や、パッと出てこなかった英単語があればぜひコメントで教えてください！",
    "⏱️ 【完走チャレンジ】何セット完走できましたか？「1セット完了！」「フル完走！」など、今日の積み上げ記録をコメント欄に残していきましょう。",
    "📖 【学習ログ】勉強開始時刻と目標をコメントに書いて、終わったら完了時刻を返信しよう！毎日の小さな記録が大きな自信になります。",
    "🎧 【自習仲間募集中】今日はどの試験・目標に向けて勉強していますか？（大学受験・TOEIC・英検・資格など）ぜひ一言残して一緒に頑張りましょう！",
]

THEME_HASHTAGS: Dict[str, List[str]] = {
    "editorial_light": ["#朝活", "#朝勉強", "#モーニングルーティン"],
    "midnight_dark": ["#深夜勉強", "#夜活", "#自習室"],
    "sepia_press": ["#大学受験", "#資格勉強", "#TOEIC勉強"],
}


def _format_duration_label(total_sec: int) -> str:
    mins = max(1, round(total_sec / 60.0))
    if mins >= 60 and mins % 60 <= 5:
        return f"{mins // 60}時間"
    if mins >= 60:
        return f"{mins // 60}時間{mins % 60}分"
    return f"{mins}分"


def _format_cadence_label(focus_sec: int, break_sec: int, sessions: int) -> str:
    f_str = f"{focus_sec // 60}分" if focus_sec >= 60 else f"{focus_sec}秒"
    b_str = f"{break_sec // 60}分" if break_sec >= 60 else f"{break_sec}秒"
    return f"{f_str}集中＋{b_str}休憩×{sessions}"


class PomodoroMetadataGenerator:
    """Generates varied, CTR-optimized & YPP-safe YouTube metadata for Pomodoro videos."""

    def generate(
        self,
        plan: PomodoroPlan,
        playlist: List[NowPlayingSlot],
    ) -> Dict[str, Any]:
        ep_num = plan.episode or 1
        ep_idx = max(0, ep_num - 1)
        theme_key = (plan.theme or "editorial_light").strip().lower()
        dur_label = _format_duration_label(plan.total_duration_sec)
        cadence = _format_cadence_label(plan.focus_sec, plan.break_sec, plan.sessions)
        word_count = len(plan.focus_cards)
        range_part = f"（No.{plan.vocab_range[0]}〜{plan.vocab_range[1]}）" if plan.vocab_range[1] > 0 else ""
        ambient_label = AMBIENT_LABELS_JA.get((plan.ambient_sound or "").strip().lower(), "自然音")

        # Use varied, non-templated CTR title for standard presets; keep custom title if user passed one
        templates = TITLE_TEMPLATES_BY_THEME.get(theme_key, TITLE_TEMPLATES_BY_THEME["editorial_light"])
        if plan.preset_name and plan.preset_name != "demo_2min":
            tpl = templates[ep_idx % len(templates)]
            yt_title = tpl.format(
                dur_label=dur_label,
                ambient=ambient_label,
                word_count=word_count,
                cadence=cadence,
                vocab_label=plan.vocab_label,
                range_part=range_part,
            )
        else:
            ep_prefix = f"#{ep_num:02d} " if plan.episode else ""
            if range_part and range_part not in plan.title:
                yt_title = f"{ep_prefix}{plan.title}{range_part}"
            else:
                yt_title = f"{ep_prefix}{plan.title}"
        yt_title = yt_title[:100]

        # Chapters block
        chapter_lines = [f"{c['timestamp']} {c['title']}" for c in plan.chapters]
        chapters_block = "\n".join(chapter_lines) if chapter_lines else "00:00 Session 1: Focus"

        # Featured quotes list in description (adds strong educational metadata & YPP value)
        quote_lines: List[str] = []
        seen_q = set()
        for q in plan.break_quotes:
            if q.quote_id in seen_q:
                continue
            seen_q.add(q.quote_id)
            quote_lines.append(f"・\"{q.quote}\" — {q.author}\n　{q.translation_ja}")
        quotes_block = "\n".join(quote_lines)

        # Unique BGM tracks used
        unique_tracks: List[str] = []
        seen_t = set()
        for slot in playlist:
            if slot.track_name not in seen_t:
                seen_t.add(slot.track_name)
                unique_tracks.append(f"・{slot.track_name}")
        bgm_block = "\n".join(unique_tracks)

        # Varied opening hook, study tip, pinned comment, and theme-tailored hashtags
        hooks = OPENING_HOOKS_BY_THEME.get(theme_key, OPENING_HOOKS_BY_THEME["editorial_light"])
        opening_hook = hooks[ep_idx % len(hooks)].format(
            dur_label=dur_label,
            ambient=ambient_label,
            cadence=cadence,
            vocab_label=plan.vocab_label,
            word_count=word_count,
            range_part=range_part,
        )
        study_tip = STUDY_TIPS[ep_idx % len(STUDY_TIPS)]
        pinned_comment = PINNED_COMMENTS[ep_idx % len(PINNED_COMMENTS)]

        highlight_line = ""
        if plan.break_quotes:
            first_q = plan.break_quotes[0]
            highlight_line = f"✨ 今回のピックアップ名言：\"{first_q.quote}\"（{first_q.author}）"

        core_hashtags = [
            "#ポモドーロ",
            "#英語勉強",
            "#作業用BGM",
            "#勉強用BGM",
            "#英単語",
            "#英語の名言",
            "#ポモドーロタイマー",
        ]
        extra_hashtags = THEME_HASHTAGS.get(theme_key, ["#大学受験英語"])
        hashtags = core_hashtags + [h for h in extra_hashtags if h not in core_hashtags]

        desc_parts = [
            opening_hook,
            "",
            study_tip,
        ]
        if highlight_line:
            desc_parts.append(highlight_line)
        desc_parts.extend([
            "",
            f"📖 集中パート：{plan.vocab_label}{range_part}（{plan.vocab_interval_sec}秒ごとに切替・3秒アクティブ想起）",
            "☕ 休憩パート：英語の格言＋語彙・構文メモ＋ラスト18秒の3語フラッシュ復習",
            f"🌿 環境音レイヤー：{ambient_label}（微音ブレンド）",
        ])
        if plan.binaural:
            desc_parts.append("🎧 イヤホン推奨：バイノーラルビート配合（集中：α波10Hz / 休憩：θ波6Hz）")
        desc_parts.extend([
            "",
            "📑 目次（チャプター）",
            chapters_block,
        ])
        if quotes_block:
            desc_parts.extend([
                "",
                "💬 今回の休憩パートに登場する英語の格言",
                quotes_block,
            ])
        if bgm_block:
            desc_parts.extend([
                "",
                "🎵 使用BGMトラック",
                bgm_block,
            ])
        desc_parts.extend([
            "",
            "────────────────────",
            "毎日の勉強ルーティンに「高評価」と「チャンネル登録」をして、",
            "スキマ時間のショート動画と合わせて英語力を仕上げていきましょう。",
            "────────────────────",
            "",
            " ".join(hashtags),
        ])

        return {
            "title": yt_title,
            "mode": "pomodoro",
            "level": "pomodoro",
            "theme": plan.theme,
            "vocab_range": list(plan.vocab_range),
            "chapters": plan.chapters,
            "description": "\n".join(desc_parts),
            "pinned_comment": pinned_comment,
            "hashtags": hashtags,
        }

    def save(self, metadata: Dict[str, Any], output_dir: Path, base_name: str) -> Tuple[Path, Path]:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        txt_path = output_dir / f"meta_{base_name}.txt"
        json_path = output_dir / f"meta_{base_name}.json"

        txt_content = (
            "=== YOUTUBE TITLE ===\n"
            f"{metadata['title']}\n\n"
            "=== PINNED COMMENT (COPY & PIN AFTER PUBLISH) ===\n"
            f"{metadata.get('pinned_comment', '')}\n\n"
            "=== YOUTUBE DESCRIPTION ===\n"
            f"{metadata['description']}\n"
        )
        txt_path.write_text(txt_content, encoding="utf-8")
        json_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("Saved Pomodoro YouTube metadata: %s", txt_path)
        return txt_path, json_path
