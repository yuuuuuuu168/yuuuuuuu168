"""scripts/update.py と scripts/badges.py のテスト。外部には接続しない。

実行: python3 -m unittest discover tests
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
<item><title>新しい|登壇 [LT]</title><description>テスト勉強会 #1
2099/1/9(金)
https://example.connpass.com/event/999999/</description>
<pubDate>Thu, 08 Jan 2099 00:00:00 -0500</pubDate><link>https://speakerdeck.com/x/new</link></item>
<item><title>上書きされない</title><description>x</description>
<pubDate>Thu, 31 Dec 2026 00:00:00 -0500</pubDate><link>{known}</link></item></channel></rss>"""


def badge(name, issued, expires=None, state="accepted", public=True):
    return {
        "badge_template": {"name": name, "image_url": "https://images.credly.com/images/u/blob"},
        "issued_at_date": issued,
        "expires_at_date": expires,
        "state": state,
        "public": public,
    }


class UpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "repo"
        shutil.copytree(REPO, self.dir, ignore=shutil.ignore_patterns(".git"))
        spec = importlib.util.spec_from_file_location("update_copy", self.dir / "scripts/update.py")
        self.u = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.u)

        self.talks = self.data("talks")
        self.articles = self.data("articles")
        self.rss = RSS.format(known=self.talks[0]["url"]).encode()
        self.items = [self.item(a["title"], a["date"], a["url"]) for a in self.articles]
        active = [c for c in self.data("certifications") if c["source"] == "credly"]
        self.badges = [
            badge(c["name"], "2001-01-01", None if c["active"] else "2002-01-01") for c in active
        ]

    def data(self, name):
        return json.loads((self.dir / f"data/{name}.json").read_text(encoding="utf-8"))

    def text(self, name):
        return (self.dir / name).read_text(encoding="utf-8")

    @staticmethod
    def item(title, date, url, private=False):
        return {"title": title, "created_at": f"{date}T00:00:00+09:00", "url": url, "tags": [{"name": "AWS"}], "private": private}

    def run_update(self, fail=False, credly=True):
        def get(url, headers=None):
            if fail:
                raise OSError("HTTP 403")
            if "speakerdeck" in url:
                return self.rss
            if "credly" in url:
                self.assertEqual(url, "https://www.credly.com/users/x/badges.json")
                return json.dumps({"data": self.badges, "metadata": {"total_pages": 1}}).encode()
            return json.dumps(self.items).encode()

        env = {"CREDLY_URL": "https://www.credly.com/users/x/badges/credly" if credly else "", "GITHUB_OUTPUT": "", "QIITA_TOKEN": ""}
        out = StringIO()
        with mock.patch.object(self.u, "get", get), mock.patch.dict(os.environ, env), mock.patch.object(sys, "argv", ["x"]), redirect_stdout(out):
            self.u.main()
        return out.getvalue()

    def test_新しい登壇だけを足し既存の登壇は上書きしない(self):
        self.run_update()
        talks = self.data("talks")
        self.assertEqual(len(talks), len(self.talks) + 1)
        self.assertEqual((talks[0]["date"], talks[0]["event"]), ("2099-01-09", "テスト勉強会 #1"))
        self.assertIn(self.talks[0], talks)
        self.assertIn(r"新しい\|登壇 \[LT\]", self.text("README.md"))

    def test_限定共有の記事は載せない(self):
        self.items.append(self.item("限定の記事", "2099-01-01", "https://example.com/p", private=True))
        self.run_update()
        self.assertNotIn("限定の記事", self.text("articles.md"))

    def test_取得に失敗しても一覧を消さない(self):
        before = [self.data(n) for n in ("talks", "articles", "certifications")]
        self.assertEqual(self.run_update(fail=True).count("::error::"), 3)
        self.assertEqual(before, [self.data(n) for n in ("talks", "articles", "certifications")])

    def test_件数が急に減ったら更新しない(self):
        self.items, self.badges = self.items[:3], self.badges[:3]
        self.assertEqual(self.run_update().count("::error::"), 2)
        self.assertEqual(len(self.data("articles")), len(self.articles))

    def test_Credlyが未設定なら資格だけ飛ばす(self):
        before = self.data("certifications")
        self.assertIn("::warning::CREDLY_URL", self.run_update(credly=False))
        self.assertEqual(before, self.data("certifications"))

    def test_資格の取得日と期限を公開しない(self):
        self.badges.append(badge("CKA: Certified Kubernetes Administrator", "2003-04-05", "2099-04-05"))
        self.run_update()
        certs = [c for c in self.data("certifications") if c["source"] == "credly"]
        self.assertTrue(all(set(c) == {"name", "active", "image", "source"} for c in certs))
        for body in (self.text("certifications.md"), json.dumps(certs)):
            self.assertNotRegex(body, r"2003.04.05|2099.04.05|取得日")
        self.assertIn("CKA", self.text("certifications.md"))

    def test_非公開と未承認と記念バッジは載せない(self):
        self.badges += [
            badge("非公開の資格", "2003-01-01", public=False),
            badge("未承認の資格", "2003-01-01", state="pending"),
            badge("AWS Certified X Early Adopter", "2003-01-01"),
        ]
        self.run_update()
        self.assertNotRegex(self.text("certifications.md"), "非公開の資格|未承認の資格|Early Adopter")

    def test_期限切れの資格にバッジを付けない(self):
        self.badges.append(badge("AWS Certified Old – Specialty", "2001-01-01", "2002-01-01"))
        self.run_update()
        valid, expired = self.text("certifications.md").split("## 有効期限が切れた資格")
        self.assertNotIn("AWS Certified Old", valid)
        self.assertIn("AWS Certified Old", expired)
        self.assertNotIn("<img", expired)

    def test_やさしい順に並べる(self):
        names = [
            "AWS Certified Solutions Architect – Professional",
            "AWS Certified Security – Specialty",
            "AWS Certified DevOps Engineer – Professional",
            "AWS Certified Solutions Architect – Associate",
            "AWS Certified Cloud Practitioner",
        ]
        ordered = sorted(names, key=lambda n: self.u.difficulty({"name": n}))
        self.assertEqual(ordered, [names[i] for i in (4, 3, 1, 2, 0)])

    def test_2回続けて動かしても内容が変わらない(self):
        self.run_update()
        before = self.text("README.md")
        self.run_update()
        self.assertEqual(before, self.text("README.md"))


class BadgesTest(unittest.TestCase):
    def test_段の個数は合計が合い隣と1つ違いになる(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("Pillow が入っていない")
        sys.path.insert(0, str(REPO / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        import badges

        for count in range(1, 25):
            plan = badges.rows_for(count)
            self.assertEqual(sum(plan), count)
            self.assertTrue(all(abs(a - b) == 1 for a, b in zip(plan, plan[1:])))


if __name__ == "__main__":
    unittest.main()
