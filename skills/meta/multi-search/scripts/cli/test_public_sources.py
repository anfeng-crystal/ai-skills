"""Real provider parsers against local response fixtures. No credentials or network."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from lxml import html
import requests


ROOT = Path(__file__).resolve().parents[1]


def load_source(relative):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    # The direct scripts use a sibling named base_engine, which varies by provider.
    with patch.dict(sys.modules), patch.object(sys, "path", [str(path.parent), *sys.path]), \
         patch("dotenv.load_dotenv", return_value=False):
        sys.modules.pop("base_engine", None)
        spec.loader.exec_module(module)
    return module


def response(body, url="https://example.invalid/", status=200):
    reply = requests.Response()
    reply._content = body.encode()
    reply.url = url
    reply.status_code = status
    return reply


class PublicSources(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("no provider network")))

    def test_toutiao_card_preserves_url_and_ignores_navigation_and_non_web_links(self):
        source = load_source("toutiao/toutiao_no_api.py").ToutiaoSearchNoAPI()
        page = html.fromstring("""
          <div class="text-xl"><a href="https://nav.invalid">nav</a></div>
          <div class="a cs-card-content">
           <div class="text-xl b"><a href="https://sou.toutiao.com/search/jump?url=https%3A%2F%2Fdocs.example%2Fpage%3Fa%3D1%26b%3D2&amp;aid=1">Python <em>asyncio</em></a></div>
           <div class="text-m">learn <em>asyncio</em></div>
           <a href="https://source.invalid">source</a>
          </div>
          <div class="cs-card-content"><div class="text-xl"><a href="javascript:void(0)">skip</a></div></div>
          """)
        self.assertEqual(source.parse_results(page), [{"title": "Python asyncio", "body": "learn asyncio",
                          "href": "https://docs.example/page?a=1&b=2", "engine": "toutiao"}])
        legacy = html.fromstring('<div class="article"><h3><a href="https://docs.example">title</a></h3></div>')
        self.assertEqual(source.parse_results(legacy)[0]["href"], "https://docs.example")

    def test_verification_pages_are_not_ordinary_empty_queries(self):
        cases = [
            ("sogou/sogou_no_api.py", "SogouSearchNoAPI", "get",
             response("<title>搜狗搜索</title>", "https://www.sogou.com/antispider/?from=web")),
            ("duckduckgo/duckduckgo_no_api.py", "DuckDuckGoHtmlSearchNoAPI", "get",
             response('<div class="anomaly-modal__modal"></div>', status=202)),
            ("duckduckgo/duckduckgo_search.py", "DuckDuckGoSearch", "post",
             response('<form id="challenge-form"></form>', status=202)),
            ("mojeek/mojeek_no_api.py", "MojeekSearchNoAPI", "get", response("<title>Captcha</title>")),
        ]
        for module, name, method, reply in cases:
            with self.subTest(source=name):
                source = getattr(load_source(module), name)()
                with patch.object(source.session, method, return_value=reply) as request, \
                     self.assertRaisesRegex(Exception, "验证"):
                    source.search("topic")
                request.assert_called_once()

    def test_bing_chinese_results_without_meta_use_http_charset_or_utf8(self):
        source = load_source("bing/bing_cn_no_api.py").BingCnSearchNoAPI()
        page = ('<li class="b_algo"><h2><a href="https://example.org">Python 基础教程</a></h2>'
                '<div class="b_caption"><p>异步编程</p></div></li>')
        for charset in ("utf-8", "gb18030", None):
            reply = response(page, "https://cn.bing.com/search")
            reply.headers["Content-Type"] = "text/html" + (f"; charset={charset}" if charset else "")
            reply.encoding = requests.utils.get_encoding_from_headers(reply.headers)
            reply._content = page.encode(charset or "utf-8")
            with self.subTest(charset=charset), patch.object(source.session, "get", return_value=reply):
                hit = source.search("topic")[0]
                self.assertEqual(hit["title"], "Python 基础教程")
                self.assertEqual(hit["body"], "异步编程")

    def test_bing_country_redirect_is_not_an_international_result(self):
        source = load_source("bing/bing_int_no_api.py").BingIntSearchNoAPI()
        page = '<li class="b_algo"><h2><a href="https://example.org">Example</a></h2></li>'
        local = response(page, "https://cn.bing.com/search")
        with patch.object(source.session, "get", return_value=local), self.assertRaisesRegex(Exception, "必应中国"):
            source.search("topic")
        with patch.object(source.session, "get", return_value=response(page, "https://www.bing.com/search")):
            self.assertEqual(source.search("topic")[0]["title"], "Example")

    def test_wikipedia_identifies_client_and_propagates_throttling_and_protocol_errors(self):
        provider = load_source("wikipedia/wikipedia_search.py")
        with patch.dict(os.environ, {"WIKIPEDIA_CONTACT": "https://example.invalid/tool"}):
            source = provider.WikipediaSearch()
        self.assertIn("MultiSearchBot/", source.session.headers["User-Agent"])
        self.assertIn("https://example.invalid/tool", source.session.headers["User-Agent"])
        limited = response("retry later", status=429)
        limited.headers["Retry-After"] = "30"
        for payload, evidence in [(limited, "Retry-After: 30"),
                                  (response('{"error":{"code":"ratelimited"}}'), "ratelimited"),
                                  (response('{"query":{}}'), "query.search"),
                                  (response('{"query":{"search":[{}]}}'), "pageid")]:
            with self.subTest(error=evidence), patch.object(source.session, "get", return_value=payload) as request:
                with self.assertRaisesRegex(Exception, evidence):
                    source.search("topic")
                request.assert_called_once()
        with patch.object(source.session, "get", return_value=response('{"query":{"search":[]}}')):
            self.assertEqual(source.search("topic"), [])
        hit = response('{"query":{"search":[{"title":"Article","pageid":42,"snippet":"<b>Example</b>"}]}}')
        with patch.object(source.session, "get", return_value=hit):
            self.assertEqual(source.search("topic"), [
                {"title": "Article", "href": "https://en.wikipedia.org/?curid=42", "body": "Example"}])


if __name__ == "__main__":
    unittest.main()
