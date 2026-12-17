# YouTube Shorts タイトル案ストック（全36パターン・ネタバレ防止設計）

> 本ストックは `config/title_templates.json` と完全同期しており、`src/title_engine.py` によって**0トークンで自動選出・A/Bタグ付与**されます。
> 鉄則：**① モバイルで見切れない前半32文字以内にフックを置く ② 4択クイズで絶対に正解をネタバレしない ③ 毎回違う心理アングルで飽きさせない**

---

## 心理アングル分類（A/Bテスト軸）

| Angle ID | 心理トリガー | 効きやすい視聴者層 |
| :--- | :--- | :--- |
| `trap_alert` | **損失回避・誤答警告**（「9割がひっかかる」「直訳厳禁」） | 全層（特にCTRが高い） |
| `speed_quiz` | **タイムアタック・即答欲求**（「5秒で即答」「制限時間5秒」） | 通勤・通学のスキマ層 |
| `rank_challenge` | **プライド・基準提示**（「合格圏」「偏差値60の壁」「上位層」） | 受験生・TOEIC学習者 |
| `curiosity_gap` | **違和感・ギャップ**（「単語は簡単なのに訳せない」「実は罠」） | 大人の学び直し・中上級者 |
| `exam_practical` | **実利・試験直結**（「入試・TOEIC超頻出」「減点されやすい」） | 目的意識の高い受験・資格層 |
| `self_check` | **実力診断・コメント誘発**（「初見で何秒？」「あなたの和訳は何点？」） | 参加型・リピーター層 |

---

## 1. 4択・空所補充クイズ（`fill_in_blank`）— 10パターン
※ 正解語句は絶対に入れず、`{teaser_hint}` には「文法単元（例：不可算名詞 / 前置詞 / 時制）」またはヒント句のみを使用。

1. `[fib_trap_01 / trap_alert]`
   `【{short_label}】9割がひっかかる定番4択。{teaser_hint}見抜ける？ #英語学習 #Shorts`
2. `[fib_trap_02 / trap_alert]`
   `【{short_label}】意外と間違える空所補充。あなたは5秒で即答できる？ #英語学習 #Shorts`
3. `[fib_speed_01 / speed_quiz]`
   `【{short_label}】5秒で即答できたら合格圏。空欄に入るのはどれ？ #英語学習 #Shorts`
4. `[fib_speed_02 / speed_quiz]`
   `【{short_label}】制限時間5秒。{teaser_hint}の4択クイズに挑戦 #英語学習 #Shorts`
5. `[fib_rank_01 / rank_challenge]`
   `【{short_label}】これ落とすと痛い！頻出英文法4択チャレンジ #英語学習 #Shorts`
6. `[fib_rank_02 / rank_challenge]`
   `【{short_label}】偏差値60の壁。空欄に最適な1つを選べる？ #英語学習 #Shorts`
7. `[fib_gap_01 / curiosity_gap]`
   `【{short_label}】簡単そうに見えて実は罠。空欄の正解わかる？ #英語学習 #Shorts`
8. `[fib_gap_02 / curiosity_gap]`
   `【{short_label}】「なんとなく」で選ぶと不正解。根拠まで言える？ #英語学習 #Shorts`
9. `[fib_exam_01 / exam_practical]`
   `【{short_label}】入試・TOEIC超頻出！{teaser_hint}の4択チェック #英語学習 #Shorts`
10. `[fib_self_01 / self_check]`
    `【{short_label}】初見で何秒で解けた？定番4択で実力テスト #英語学習 #Shorts`

---

## 2. 難関構文解体（`syntax_complex`）— 8パターン

11. `[syn_rank_01 / rank_challenge]`
    `【{short_label}】「{core_phrase}」構造を見抜いて訳せる？｜難関構文 #英語学習 #Shorts`
12. `[syn_rank_02 / rank_challenge]`
    `【{short_label}】これが一読で訳せれば上位層。難関構文を5秒で解剖 #英語学習 #Shorts`
13. `[syn_trap_01 / trap_alert]`
    `【{short_label}】直訳すると意味不明？「{core_phrase}」の正体 #英語学習 #Shorts`
14. `[syn_trap_02 / trap_alert]`
    `【{short_label}】9割が読み違える構文。「{core_phrase}」に注意 #英語学習 #Shorts`
15. `[syn_speed_01 / speed_quiz]`
    `【{short_label}】5秒でSとVを見つけられる？「{core_phrase}」 #英語学習 #Shorts`
16. `[syn_gap_01 / curiosity_gap]`
    `【{short_label}】単語は簡単なのに訳せない。「{core_phrase}」の罠 #英語学習 #Shorts`
17. `[syn_exam_01 / exam_practical]`
    `【{short_label}】長文読解で差がつく構文「{core_phrase}」を完全攻略 #英語学習 #Shorts`
18. `[syn_self_01 / self_check]`
    `【{short_label}】初見で訳せたらすごい。「{core_phrase}」に挑戦 #英語学習 #Shorts`

---

## 3. 英文和訳（`translation`）— 6パターン

19. `[tr_rank_01 / rank_challenge]`
    `【{short_label}】「{core_phrase}」自然に訳せれば合格レベル #英語学習 #Shorts`
20. `[tr_trap_01 / trap_alert]`
    `【{short_label}】そのまま訳すと不自然。「{core_phrase}」の正しい和訳 #英語学習 #Shorts`
21. `[tr_speed_01 / speed_quiz]`
    `【{short_label}】5秒で和訳できる？「{core_phrase}」｜英文和訳 #英語学習 #Shorts`
22. `[tr_gap_01 / curiosity_gap]`
    `【{short_label}】知っている単語だけなのに訳せない一文に挑戦 #英語学習 #Shorts`
23. `[tr_exam_01 / exam_practical]`
    `【{short_label}】記述模試で減点されやすい英文和訳「{core_phrase}」 #英語学習 #Shorts`
24. `[tr_self_01 / self_check]`
    `【{short_label}】あなたの和訳は何点？「{core_phrase}」を5秒で訳そう #英語学習 #Shorts`

---

## 4. 熟語・誤訳トラップ（`idiom_trap`）— 6パターン

25. `[idm_trap_01 / trap_alert]`
    `【{short_label}】9割が誤訳する「{core_phrase}」本当の意味は？ #英語学習 #Shorts`
26. `[idm_trap_02 / trap_alert]`
    `【{short_label}】直訳厳禁！「{core_phrase}」に隠された意味 #英語学習 #Shorts`
27. `[idm_gap_01 / curiosity_gap]`
    `【{short_label}】「{core_phrase}」をそのまま訳した人、要注意です #英語学習 #Shorts`
28. `[idm_speed_01 / speed_quiz]`
    `【{short_label}】5秒で意味が出る？誤訳しやすい「{core_phrase}」 #英語学習 #Shorts`
29. `[idm_exam_01 / exam_practical]`
    `【{short_label}】入試・TOEICで狙われる熟語トラップ「{core_phrase}」 #英語学習 #Shorts`
30. `[idm_self_01 / self_check]`
    `【{short_label}】初見で引っかからずに訳せる？「{core_phrase}」 #英語学習 #Shorts`

---

## 5. 語法・ニュアンス（`grammar_nuance`）— 6パターン

31. `[grm_gap_01 / curiosity_gap]`
    `【{short_label}】微妙な違いがわかる？「{core_phrase}」の語法 #英語学習 #Shorts`
32. `[grm_trap_01 / trap_alert]`
    `【{short_label}】実は意味が変わる？「{core_phrase}」の語順トラップ #英語学習 #Shorts`
33. `[grm_speed_01 / speed_quiz]`
    `【{short_label}】5秒で違和感に気づける？「{core_phrase}」の文法 #英語学習 #Shorts`
34. `[grm_rank_01 / rank_challenge]`
    `【{short_label}】上級者ほど正確に使い分ける「{core_phrase}」 #英語学習 #Shorts`
35. `[grm_exam_01 / exam_practical]`
    `【{short_label}】英作文・正誤問題で狙われる「{core_phrase}」 #英語学習 #Shorts`
36. `[grm_self_01 / self_check]`
    `【{short_label}】ネイティブ感覚で見抜ける？「{core_phrase}」 #英語学習 #Shorts`

---

## 運用ルール（カスタム指定）

Blueprint JSON（`input/queue.json`）で以下を任意指定できます（省略時は自動最適選出）：
- `"title_angle": "trap_alert"` — 特定の心理アングルを強制指定（A/Bテスト用）
- `"teaser_hint": "接続詞と前置詞"` — 4択タイトルにネタバレしない単元ヒントを差し込み
- `"custom_title": "..."` — 特別な企画回のみ手動タイトルで上書き
