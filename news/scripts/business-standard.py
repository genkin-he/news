# -*- coding: UTF-8 -*-
import json
import re
from datetime import datetime, timedelta, timezone

import requests
from bs4 import BeautifulSoup
from util.spider_util import SpiderUtil

# 2026-11-19：原列表接口 apibs.business-standard.com 需要前端混淆过的 listData 参数，已返回 400，改读官方 RSS。
# 2026-12-31：business-standard.com 整站（RSS、列表页、详情页）在 Akamai 层按出口 IP 封了 GitHub runner，
#   自 2026-12-29 17:16 起一律 403 Access Denied，换 TLS 指纹无效，代理池里的代理也都失效。
#   改为经 Google AMP Cache 读取：列表取 /amp/latest-news，详情取 /amp/<path>，由 Google 回源，不受封 IP 影响。
#   入库链接仍写原站地址（去掉 /amp/），与以前的链接一致，CMS 按链接去重不会重复入库。
SITE = "https://www.business-standard.com"
AMP_CACHE = "https://www-business--standard-com.cdn.ampproject.org/c/s/www.business-standard.com"
list_url = AMP_CACHE + "/amp/latest-news"
filename = "./news/data/businessstandard/list.json"
util = SpiderUtil()

KEEP_POSTS = 10
MAX_NEW_PER_RUN = 3
LOCAL_TZ = timezone(timedelta(hours=8))
# 文章链接形如 /amp/<栏目>/<子栏目>/<slug>-126123100675_1.html，数字是 1 + YYMMDD + 序号
ARTICLE_PATH = re.compile(r"https://www\.business-standard\.com/(?:amp/)?((?:[a-z0-9-]+/)+[a-z0-9-]+-\d{12}_1\.html)")
# 正文里的广告位（空的 .row、amp-ad）、换行占位（small.brtag）
NOISE_SELECTOR = "amp-ad, .row, small.brtag, script, style"

headers = {
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "accept-language": "en-US,en;q=0.9",
    "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36",
}


def fetch(url):
    response = requests.get(url, headers=headers, timeout=util.request_timeout(5))
    if response.status_code != 200:
        util.log_action_error("request error: {}, url: {}".format(response.status_code, url))
        return None
    return response.text


def list_paths():
    html = fetch(list_url)
    if html is None:
        return []
    paths = []
    for path in ARTICLE_PATH.findall(html):
        if path not in paths:
            paths.append(path)
    if not paths:
        util.log_action_error("no article link found in {}".format(list_url))
    return paths


def format_pub_date(soup):
    for script in soup.find_all("script", type="application/ld+json"):
        match = re.search(r'"datePublished"\s*:\s*"([^"]+)"', script.string or "")
        if match:
            try:
                return datetime.fromisoformat(match.group(1)).astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                break
    return util.current_time_string()


def meta(soup, prop):
    tag = soup.find("meta", attrs={"property": prop})
    return (tag.get("content") or "").strip() if tag else ""


def get_detail(path):
    url = "{}/amp/{}".format(AMP_CACHE, path)
    util.info("link: {}".format(url))
    html = fetch(url)
    if html is None:
        return None
    soup = BeautifulSoup(html, "lxml")
    content = soup.select_one(".content-mainstory-data")
    if content is None:
        util.log_action_error(".content-mainstory-data not found: {}".format(url))
        return None
    for element in content.select(NOISE_SELECTOR):
        element.decompose()
    title = meta(soup, "og:title") or (soup.h1.get_text(strip=True) if soup.h1 else "")
    if not title or not content.get_text(strip=True):
        util.log_action_error("empty title or content: {}".format(url))
        return None
    return {
        "title": title,
        "description": str(content).strip(),
        "image": meta(soup, "og:image"),
        "pub_date": format_pub_date(soup),
    }


def run():
    data = util.history_posts(filename)
    articles = data["articles"]
    links = set(data["links"])
    new_articles = []

    for path in list_paths():
        if len(new_articles) >= MAX_NEW_PER_RUN or util.out_of_time():
            break
        link = "{}/{}".format(SITE, path)
        if link in links:
            continue
        detail = get_detail(path)
        if not detail:
            continue
        links.add(link)
        new_articles.append(
            {
                "title": detail["title"],
                "description": detail["description"],
                "link": link,
                "image": detail["image"],
                "pub_date": detail["pub_date"],
                "source": "business-standard",
                "kind": 1,
                "language": "en",
            }
        )

    util.info("new articles: {}".format(len(new_articles)))
    if new_articles:
        util.write_json_to_file((new_articles + articles)[:KEEP_POSTS], filename)


if __name__ == "__main__":
    util.execute_with_timeout(run)
