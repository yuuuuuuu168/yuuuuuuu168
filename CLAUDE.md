# 実績整理ページ（GitHubプロフィール）

Yuuuuuuu (@ec2_on_aws) の登壇・記事・資格をまとめたページ。`README.md` が https://github.com/yuuuuuuu168 のトップに表示される。プロフィールに出すため、リポジトリは public のままにする。

## 守ること

- **個人情報を書かない。** 本名、勤務先、Credly のプロフィールURL（本名が入っている）は、ファイル・コミットメッセージ・ログのどこにも出さない。名義は「Yuuuuuuu (@ec2_on_aws)」でそろえる。Credly の個別バッジページへのリンクも、本名が表示されるので張らない。
- **資格の取得日を載せない。** ページにも `data/` にも入れない。取得日を推測できる Credly の有効期限も保存しない。
- **期限切れの資格にバッジを付けない。** AWS のバッジは、有効な資格を示すときだけ使える。期限切れの資格は名前だけを一覧の最後に載せる。
- **バッジ画像を加工しない。** 色・比率・形は変えず、間隔も空ける。AWS ロゴ単体は使わない。
- **資格はやさしい順に並べる。** Foundational → Associate → Specialty → Professional。同じレベルの中の順番は `scripts/update.py` の `DIFFICULTY` で決める。マイクロクレデンシャルは対象外。
- **Qiita の限定共有記事を載せない。**

## ファイルの役割

| ファイル | 編集のしかた |
|---|---|
| `README.md` | 手で直してよい。ただし `<!-- 名前:start -->` と `<!-- 名前:end -->` の間は自動更新で上書きされる。目印は消さない |
| `talks.md` `articles.md` `certifications.md` | 直接直さない。`scripts/update.py` の `render` を直す |
| `data/talks.json` | 登録済みの登壇は手で直してよい（自動更新では新しい登壇だけが足される） |
| `data/articles.json` | 直接直さない。毎回 Qiita の内容に置き換わる |
| `data/certifications.json` | `"source": "manual"` の資格だけ手で直す。Credly にない資格（OCI など）はここに足す |
| `assets/banner.svg` | 絵は手で直してよい。`n-talks` `n-articles` `n-certs` の数字は自動で入る |
| `assets/badges-*.png` | 直接直さない。`scripts/badges.py` が作る |

手で足す資格の書き方。`expires` は省略でき、書くと期限が来たときに期限切れの一覧へ移る。

```json
{"name": "資格名", "expires": "YYYY-MM-DD", "source": "manual"}
```

## 自動更新

`.github/workflows/update.yml` が毎月1日 9:17（日本時間）に動き、main に直接コミットする。

- 登壇は Speaker Deck の RSS から取る。説明欄の1行目をイベント名、最初の `YYYY/MM/DD` を開催日として読む
- 記事は Qiita API から取る
- 資格は Credly から取る。URL は Secrets の `CREDLY_URL`。未設定なら資格だけ飛ばす
- 取得に失敗した側は前回のデータを残し、実行を失敗扱いにして気づけるようにしている

## 作業の手順

1. `git pull` する（自動更新のコミットが入っていることがある）
2. 直す
3. 表示を作り直す：`python3 scripts/update.py --offline`（外部に接続しない）
4. テストする：`python3 -m unittest discover tests`
5. 差分に個人情報や取得日が入っていないか確かめてからコミットする

`scripts/update.py` は標準ライブラリだけで動かす。Pillow を使うのは `scripts/badges.py` だけ。バッジ画像の仕上がりは、手元か Actions の手動実行（`gh workflow run update.yml`）で確かめる。

ページの文章は「です・ます」で短く書く。登壇回数などの数字や経歴は、確認できたものだけを書く。
