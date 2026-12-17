"""Prepare YouTube upload CSV and meta_*.json files for Common Test Listening Shorts."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    master_path = ROOT / "input" / "listening" / "master_queue.json"
    master = json.loads(master_path.read_text(encoding="utf-8"))
    rows = []

    for bp in master:
        vid_id = bp["id"]
        qnum = bp["question_number"]
        theme = bp["theme"]
        mp4 = ROOT / "output" / "videos" / f"{vid_id}.mp4"
        meta_txt = ROOT / "output" / "metadata" / f"meta_{vid_id}.txt"
        meta_json = ROOT / "output" / "metadata" / f"meta_{vid_id}.json"
        title = f"【共通テスト英語リスニング】Q.{qnum:02d} {theme}｜1発で聞き取れる？ #shorts"
        exp = bp["explanation_card"]
        desc = (
            f"大学入学共通テスト 英語リスニング予想問題（Q.{qnum:02d}：{theme}）\n"
            "音声を聞いて ①〜④ のイラストから正解を選んでください！\n\n"
            f"■ 設問\n{bp['question_en']}\n（{bp['question_ja']}）\n\n"
            f"■ 復習メモ\n・重要語彙：{exp['vocab']}\n\n"
            "保存して本番前の耳慣らしに活用してください！\n"
            "#shorts #共通テスト #英語リスニング #大学受験 #英語学習\n\n"
            "音声クレジット：VOICEVOX:青山龍星"
        )
        circled = {1: "①", 2: "②", 3: "③", 4: "④"}
        script_lines = "\n".join(f"{t['speaker']}: {t['text']}" for t in bp["dialogue"])
        pinned_comment = (
            f"【Q.{qnum:02d} 英語スクリプト＆正解】\n"
            f"{script_lines}\n\n"
            f"正解：{circled[bp['answer']]}（{bp['answer_label_ja']}）\n"
            f"・根拠：{exp['basis']}\n"
            f"・落とし穴：{exp['trap']}\n\n"
            "聞き取れましたか？初見で正解できたら👍、ひっかかったら💡で教えてください！"
        )
        meta_obj = {
            "title": title,
            "description": desc,
            "pinned_comment": pinned_comment,
            "hashtags": ["#shorts", "#共通テスト", "#英語リスニング", "#大学受験", "#英語学習"],
            "level": "standard",
            "question_format": "listening",
            "title_template_id": "listening_common_test",
            "title_angle": "common_test_listening",
            "hook_template_id": "listening_4choice",
        }
        meta_json.write_text(json.dumps(meta_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        rows.append({
            "fingerprint": vid_id,
            "sentence": bp["question_en"],
            "video_path": str(mp4),
            "metadata_txt": str(meta_txt),
            "youtube_title": title,
            "thumbnail_path": "",
            "level": "standard",
            "question_format": "listening",
        })

    csv_path = ROOT / "output" / "listening_upload_queue.csv"
    fieldnames = [
        "fingerprint", "sentence", "video_path", "metadata_txt",
        "youtube_title", "thumbnail_path", "level", "question_format",
    ]
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f"Prepared {len(rows)} items -> {csv_path}")


if __name__ == "__main__":
    main()
