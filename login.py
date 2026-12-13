"""最初に一度だけ、手元のパソコンで実行する（お母さまのAudibleアカウントでログイン）。

  pip install -r requirements.txt
  python login.py

1. 表示されたURLをブラウザで開き、お母さまのAmazonアカウントでログイン
2. ログイン後「ページが見つかりません」の画面になったら、そのアドレスバーのURLを丸ごとコピーして貼り付け
3. auth.json ができる → 中身を GitHub の Secret「AUDIBLE_AUTH」に貼る

auth.json はパスワードと同じくらい大切なものです。人に送ったり、GitHubにそのまま上げたりしないでください。
"""
import audible

auth = audible.Authenticator.from_login_external(locale="jp")
auth.to_file("auth.json", encryption=False)
print("auth.json を作成しました。")
