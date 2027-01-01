#!/usr/bin/env python3
"""登壇(Speaker Deck)・記事(Qiita)・資格(Credly)の一覧を取得し、README.md などを更新する。

標準ライブラリだけで動く。取得に失敗した側は前回のデータをそのまま使う。
手元で表示だけ作り直すとき: python3 scripts/update.py --offline
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TALKS = ROOT / "data/talks.json"
ARTICLES = ROOT / "data/articles.json"
CERTS = ROOT / "data/certifications.json"
SPEAKERDECK_RSS = "https://speakerdeck.com/yuuuuuuu168.rss"
QIITA_USER = "ec2_on_aws"
RECENT = 5  # README に出す件数
JST = dt.timezone(dt.timedelta(hours=9))


def get(url, headers=None):
    req = urllib.request.Request(
        url, headers={"User-Agent": "yuuuuuuu168-profile-updater", **(headers or {})}
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read()


def parse_talks(xml):
    """説明欄の1行目をイベント名、最初の YYYY/MM/DD を開催日として読む。"""
    talks = []
    for item in ET.fromstring(xml).iter("item"):
        desc = (item.findtext("description") or "").strip()
        published = parsedate_to_datetime(item.findtext("pubDate"))
        found = re.search(r"(20\d\d)/(\d{1,2})/(\d{1,2})", desc)
        date = (
            "{}-{:0>2}-{:0>2}".format(*found.groups())
            if found
            else published.date().isoformat()
        )
        event_url = re.search(r"https://[\w.-]*connpass\.com/event/\d+/?", desc)
        talks.append(
            {
                "date": date,
                "title": item.findtext("title").strip(),
                "url": item.findtext("link").strip(),
                "event": desc.splitlines()[0].strip() if desc else "",
                "event_url": event_url.group(0) if event_url else "",
            }
        )
    if not talks:
        raise ValueError("Speaker Deck の RSS に登壇が1件もない")
    return talks


def merge_talks(old, new):
    """登録済みの登壇は手直しを残すため上書きせず、新しいものだけ足す。"""
    known = {t["url"] for t in old}
    return old + [t for t in new if t["url"] not in known]


def fetch_articles():
    token = os.environ.get("QIITA_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    items, page = [], 1
    while True:
        url = f"https://qiita.com/api/v2/users/{QIITA_USER}/items?per_page=100&page={page}"
        batch = json.loads(get(url, headers))
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def parse_articles(items):
    return [
        {
            "date": i["created_at"][:10],
            "title": i["title"].strip(),
            "url": i["url"],
            "tags": [t["name"] for t in i["tags"]],
        }
        for i in items
        if not i["private"]  # 限定共有記事は載せない
    ]


def check_count(name, old, new):
    """取得結果が急に減ったときは異常とみなし、一覧を消さない。"""
    if len(new) < len(old) * 0.8:
        raise ValueError(f"{name}の件数が急に減った（{len(old)} → {len(new)}）")
    return new


def parse_certs(data, today):
    """新しい順に並べ、同名は新しい方だけ残す。取得日と期限は公開しないので保存しない。"""
    if data.get("metadata", {}).get("total_pages", 1) > 1:
        raise ValueError("Credly の結果が複数ページに分かれている")
    badges = [b for b in data["data"] if b.get("public", True) and b["state"] == "accepted"]
    certs = {}
    for b in sorted(badges, key=lambda b: b["issued_at_date"], reverse=True):
        name = b["badge_template"]["name"].strip()
        if "Early Adopter" in name:  # 早期受験の記念バッジは資格に数えない
            continue
        certs.setdefault(
            name,
            {
                "name": name,
                "active": not b["expires_at_date"] or b["expires_at_date"] >= today,
                "image": b["badge_template"].get("image_url") or "",
                "source": "credly",
            },
        )
    # SysOps Administrator は CloudOps Engineer に改称されたので二重に数えない
    if any("CloudOps Engineer" in n for n in certs):
        certs = {n: c for n, c in certs.items() if "SysOps Administrator" not in n}
    return list(certs.values())


def merge_certs(old, new):
    """Credly の分だけ入れ替え、手で足した分（source: manual）は残す。"""
    credly = [c for c in old if c["source"] == "credly"]
    return check_count("資格", credly, new) + [c for c in old if c["source"] != "credly"]


def cert_group(name):
    if name.endswith("Demonstrated"):
        return "AWSマイクロクレデンシャル"
    if name.startswith("AWS Certified"):
        return "AWS認定"
    if name.startswith("Claude Certified"):
        return "Claude認定"
    return "そのほか"


# 同じレベルの中での並び（やさしい順）。好みで入れ替えてよい。ここにない資格は、そのレベルの最後に並ぶ
DIFFICULTY = [
    "Cloud Practitioner", "AI Practitioner",
    "Solutions Architect", "Developer – Associate", "CloudOps Engineer", "Data Engineer", "Machine Learning Engineer",
    "Security – Specialty", "Advanced Networking",
    "DevOps Engineer", "Generative AI Developer",
    "Claude Certified Associate", "Claude Certified Developer", "Claude Certified Architect",
    "Terraform Associate", "OCI Architect",
    "Kubernetes Application Developer", "Kubernetes Administrator", "Kubernetes Security Specialist",
]


def difficulty(cert):
    """やさしい順に並べるためのキー。まず公式のレベル、次に DIFFICULTY の順で比べる。"""
    name = cert["name"]
    if "Practitioner" in name or "Fundamentals" in name:
        level = 0
    elif "Professional" in name:
        level = 3
    elif "Associate" in name or "Foundations" in name:
        level = 1
    else:
        level = 2  # Specialty など
    if name.endswith("Solutions Architect – Professional"):
        return level, len(DIFFICULTY) - 1  # Professional の中では最後に置く
    return level, next((i for i, k in enumerate(DIFFICULTY) if k in name), len(DIFFICULTY))


def split_certs(certs, today):
    """有効な資格をグループ別に、期限切れの資格を一覧で返す。"""
    groups = {g: [] for g in ("AWS認定", "AWSマイクロクレデンシャル", "Claude認定", "そのほか")}
    expired = []
    for c in certs:
        # expires は手で足した資格にだけある
        if not c.get("active", True) or c.get("expires", today) < today:
            expired.append(c)
        else:
            groups[cert_group(c["name"])].append(c)
    return {g: sorted(cs, key=difficulty) for g, cs in groups.items() if cs}, expired


def badge(cert, size):
    """Credly が配信しているバッジ画像を、手を加えずに表示する。"""
    if not cert.get("image"):
        return ""
    # 高解像度の画面でもぼやけないよう、表示の2倍の大きさで受け取る
    src = cert["image"].replace("credly.com/images/", f"credly.com/size/{size * 2}x{size * 2}/images/")
    return f'<img src="{src}" width="{size}" height="{size}" alt="{html.escape(cert["name"])}">'


def badge_wall(certs, size):
    return '<p align="center">\n' + "\n".join(f"  {badge(c, size)}&nbsp;" for c in certs if c.get("image")) + "\n</p>"


def cert_rows(certs):
    rows = ["| | 資格 |", "|:---:|---|"]
    return "\n".join(rows + [f"| {badge(c, 64)} | {esc(c['name'])} |" for c in certs])


def banner(talks, articles, groups):
    """バナーの数字を差し替える。"""
    counts = {"talks": len(talks), "articles": len(articles), "certs": sum(map(len, groups.values()))}
    path = ROOT / "assets/banner.svg"
    svg = path.read_text(encoding="utf-8")
    for key, value in counts.items():
        svg, hits = re.subn(rf'(<text id="n-{key}"[^>]*>)\d*(</text>)', rf"\g<1>{value}\g<2>", svg)
        if hits != 1:
            raise ValueError(f"banner.svg に n-{key} が見つからない")
    path.write_text(svg, encoding="utf-8")


def day(date):
    """表の中で日付が折り返さないようにする。"""
    return date.replace("-", "\u2011") if date else "-"


def esc(text):
    return re.sub(r"([\\|\[\]<>*_`])", r"\\\1", " ".join(text.split()))


def link(text, url):
    return f"[{esc(text)}]({url})" if url else esc(text)


def talk_rows(talks):
    rows = ["| 日付 | イベント | タイトル |", "|---|---|---|"]
    rows += [
        f"| {day(t['date'])} | {link(t['event'], t['event_url'])} | {link(t['title'], t['url'])} |"
        for t in talks
    ]
    return "\n".join(rows)


def by_year(items, render):
    years = sorted({i["date"][:4] for i in items}, reverse=True)
    return "\n\n".join(
        f"## {y}年\n\n" + render([i for i in items if i["date"].startswith(y)])
        for y in years
    )


def article_rows(articles):
    rows = ["| 日付 | タイトル | タグ |", "|---|---|---|"]
    rows += [
        f"| {day(a['date'])} | {link(a['title'], a['url'])} | {esc(', '.join(a['tags']))} |"
        for a in articles
    ]
    return "\n".join(rows)


def replace_block(text, name, body):
    pattern = re.compile(rf"(<!-- {name}:start -->\n).*?(<!-- {name}:end -->)", re.S)
    text, count = pattern.subn(lambda m: f"{m[1]}{body}\n{m[2]}", text)
    if count != 1:
        raise ValueError(f"README.md に {name} の目印が1組だけあるようにしてください")
    return text


def render(talks, articles, certs, today):
    groups, expired = split_certs(certs, today)
    banner(talks, articles, groups)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    recent = "\n".join(
        f"- {a['date']} {link(a['title'], a['url'])}" for a in articles[:RECENT]
    )
    for name, body in {
        "talks": talk_rows(talks[:RECENT]),
        "talks-link": f"→ [すべての登壇（{len(talks)}件）](talks.md)",
        "articles": recent,
        "articles-link": f"→ [すべての記事（{len(articles)}件）](articles.md)",
        "certs-aws": badge_wall(groups.get("AWS認定", []), 120),
        "certs-claude": badge_wall(groups.get("Claude認定", []), 120),
        "certs-link": "→ [資格一覧（" + "、".join(f"{g} {len(cs)}" for g, cs in groups.items()) + "）](certifications.md)",
        "updated": f"<sub>登壇・記事・資格は毎月1日に自動更新しています（最終更新：{today}）</sub>",
    }.items():
        readme = replace_block(readme, name, body)
    (ROOT / "README.md").write_text(readme, encoding="utf-8")

    note = "<!-- scripts/update.py が作るファイルです。直接編集しても次の更新で消えます。 -->\n"
    (ROOT / "talks.md").write_text(
        f"{note}# 登壇一覧\n\n全{len(talks)}件。資料は[Speaker Deck](https://speakerdeck.com/yuuuuuuu168)に置いています。\n\n"
        + by_year(talks, talk_rows) + "\n\n[← トップに戻る](README.md)\n",
        encoding="utf-8",
    )
    (ROOT / "articles.md").write_text(
        f"{note}# 記事一覧\n\n[Qiita](https://qiita.com/{QIITA_USER})に書いた全{len(articles)}件です。\n\n"
        + by_year(articles, article_rows) + "\n\n[← トップに戻る](README.md)\n",
        encoding="utf-8",
    )

    sections = [f"## {g}（{len(cs)}）\n\n{cert_rows(cs)}" for g, cs in groups.items()]
    slides = [
        f"- [{label}](assets/{name})"
        for label, name in (
            ("AWS認定", "badges-aws.png"),
            ("AWSマイクロクレデンシャル", "badges-aws-micro.png"),
            ("Claude認定", "badges-claude.png"),
        )
        if groups.get(label)
    ]
    if slides:
        sections.append("## スライド用のバッジ画像\n\n有効な資格だけを並べた、背景が透明のPNGです。\n\n" + "\n".join(slides))
    if expired:
        sections.append("## 有効期限が切れた資格\n\n" + "\n".join(f"- {esc(c['name'])}" for c in expired))
    (ROOT / "certifications.md").write_text(
        f"{note}# 資格一覧\n\n種類ごとに、やさしいものから順に並べています（マイクロクレデンシャルを除く）。\n\n" + "\n\n".join(sections) + "\n\n[← トップに戻る](README.md)\n",
        encoding="utf-8",
    )


def newest_first(items):
    return sorted(items, key=lambda i: i["date"], reverse=True)


def main():
    talks = json.loads(TALKS.read_text(encoding="utf-8"))
    articles = json.loads(ARTICLES.read_text(encoding="utf-8"))
    certs = json.loads(CERTS.read_text(encoding="utf-8"))
    today = dt.datetime.now(JST).date().isoformat()
    failed = []
    if "--offline" not in sys.argv:
        try:
            talks = merge_talks(talks, parse_talks(get(SPEAKERDECK_RSS)))
        except Exception as e:
            failed.append(f"Speaker Deck: {e}")
        try:
            articles = check_count("記事", articles, parse_articles(fetch_articles()))
        except Exception as e:
            failed.append(f"Qiita: {e}")
        # URL に本名が入るため、コードには書かず Secrets から受け取る
        credly = os.environ.get("CREDLY_URL", "").strip().rstrip("/")
        if credly:
            try:
                base = credly.split("/badges")[0]
                certs = merge_certs(certs, parse_certs(json.loads(get(f"{base}/badges.json")), today))
            except Exception as e:
                failed.append(f"Credly: {e}")
        else:
            print("::warning::CREDLY_URL が未設定のため、資格は更新していません。")

    talks, articles = newest_first(talks), newest_first(articles)
    for path, data in ((TALKS, talks), (ARTICLES, articles), (CERTS, certs)):
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    render(talks, articles, certs, today)
    print(f"登壇 {len(talks)}件、記事 {len(articles)}件、資格 {len(certs)}件")
    for message in failed:
        print(f"::error::取得に失敗したため前回のデータを使いました。{message}")
    if failed and os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("failed=true\n")


if __name__ == "__main__":
    main()
