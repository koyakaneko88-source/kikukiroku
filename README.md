# きくきろく（Audible の聴いた記録）

お母さまの Audible（日本）のライブラリを毎日記録して、iPhone で見られるページにします。

- **今週**: 今週聴いた本・聞き始めた日・聴いた曜日・進み具合（‹ › で前の週も見られます）
- **これまで**: 全部の本を最近聴いた順に。題名・著者・シリーズで検索、「途中／聴き終えた／まだ」で絞り込み
- **本をタップ**: 表紙・著者・ナレーター・ジャンル・シリーズ（巻）・長さ・購入日・聞き始め・聴き終えた日・聴いた日

## 知っておくこと
- Audible に公式の仕組みは無いので、非公式ライブラリ（audible）を使っています。Audible 側の変更で動かなくなることがあります。
- 星とメモは Google スプレッドシート（gas/Code.gs）に保存。ページを ?k=<デプロイID> 付きで開くと有効になる
- 「聞き始めた日」「聴いた日」は Audible に記録が無いため、**このツールを動かし始めた日から**記録します。それより前に始めた本は「○月○日より前」と表示されます。

## 最初の設定（あなたが一度だけ）
1. 手元のパソコンでログイン情報を作る（お母さまの Amazon アカウントで）
   ```bash
   pip install -r requirements.txt
   python login.py
   ```
   表示された URL をブラウザで開いてログイン → 「ページが見つかりません」になったら、そのアドレスバーの URL を貼り付け → `auth.json` ができる
2. GitHub の このリポジトリ → Settings → Secrets and variables → Actions → New repository secret
   名前 `AUDIBLE_AUTH`、値に `auth.json` の中身を丸ごと貼る。貼ったら `auth.json` は削除してOK
3. Settings → Pages → Source を **GitHub Actions** にする
4. Actions → 「毎日の記録」→ Run workflow で一度手動実行
5. 表示された URL をお母さまの iPhone の Safari で開き、共有ボタン →「ホーム画面に追加」

以後は 1 時間ごとに自動で更新されます（GitHub が混むと間引かれます）。

## 困ったとき
- 更新が止まった → Actions の実行結果を見る。ログイン切れなら 1〜2 をやり直す
- 手元で画面だけ確かめる → `python fetch.py --build` で `site/index.html` ができる
- テスト → `pytest`

## 確認用ページ
- `preview/template.html` を直すと https://koyakaneko88-source.github.io/kikukiroku/preview/ に出る（お母さまのページは変わらない）
- OK なら `preview/template.html` を `template.html` にコピーして反映
