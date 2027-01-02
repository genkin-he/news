# -*- coding: UTF-8 -*-
import urllib.request  # 发送请求
from datetime import datetime, timedelta, timezone
from util.spider_util import SpiderUtil
from bs4 import BeautifulSoup

headers = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
    "accept-language": "zh-CN,zh;q=0.9,en;q=0.8",
    "cache-control": "no-cache",
    "pragma": "no-cache",
    "priority": "u=0, i",
    "sec-ch-ua": '"Google Chrome";v="131", "Chromium";v="131", "Not_A Brand";v="24"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"macOS"',
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
    "cookie": "XSRF-TOKEN=eyJpdiI6ImdjOFpxSUxVT29BK05zcFRkZGRUYmc9PSIsInZhbHVlIjoidzJIY0VqMVdRTHU0RHVHK3Q1R3VrVmhNckEwSzJmaUxBaDE0dEFQNHVUaHhSXC9QNGpGazRPTkViWGMyMkVPbUZYQnp5cGlXRmt3REdNSlNuOW9maVNnPT0iLCJtYWMiOiI2MjJiMGI0MzhjZjY4YmI5OGM2YzQ5NzA2MTY4ZmJkM2VjYTFlM2MyZjFkMjVhNmYwYjQxNTUzMGE3NDJmOTYxIn0%3D; bioon_session=eyJpdiI6IldhaTh1WVFXeXg5eHUwWXRSSHRrUWc9PSIsInZhbHVlIjoiUkRoUGZYMnV2U00xc2gwMDFpMCtJV0U0bWFWb1Bhclk3bDVwWFVjUEhcL0xZdXVYZlFHSm03M2tHMzR6UEN1QllHSkJrNERERklKYmpkXC9ZTUFrVnZmZz09IiwibWFjIjoiNzA1NjkzZWU3OWU2YjA2MTYwZDIxMDU4ZWY3NDEzNzAwZWRhZGNmMTliODg4OGM0YTkwYTM1YjcwYzM2NDNhNiJ9; _ga_Q9WJ5CGWD2=GS1.1.1737343905.1.0.1737343905.0.0.0; _ga=GA1.1.1580633639.1737343906; Hm_lvt_1e2aa76b9e893c2641e3129643165132=1737343906; Hm_lpvt_1e2aa76b9e893c2641e3129643165132=1737343906; HMACCOUNT=6B118520F26BD1AD; gr_user_id=d60314aa-2af4-49b7-936b-493b650d5e93; aea9aa242cc95dc5_gr_session_id=8380781d-460d-4eb9-8a77-e6bb8367b234; msStatisUserId=1737343906099_d461b2e2; aea9aa242cc95dc5_gr_session_id_sent_vst=8380781d-460d-4eb9-8a77-e6bb8367b234",
}

base_url = "https://www.bioon.com/"
filename = "./news/data/bioon/list.json"
current_links = []
util = SpiderUtil()

# execute_with_timeout 的预算为 10 秒。原实现两处固定 timeout=5，且 urlopen 的 timeout
# 对每次 socket 操作各计一次，最坏远超预算，站点一慢就被外层强杀且零产出
# （CI 日志里的 "TimeoutError('The read operation timed out')"）。
# 交给 request_timeout 按剩余预算收敛，慢的那次会先自己超时，已抓到的仍能落盘。
REQUEST_TIMEOUT = 4
MAX_POSTS = 2
SHELL = object()  # get_detail 的返回值：微信跳转壳页
# 列表日期早于这么多天的条目视为置顶，不参与「遇到已入库即停」的判断
PINNED_DAYS = 2


def get_detail(link):
    if link in current_links:
        return ""
    util.info("link: {}".format(link))
    current_links.append(link)
    request = urllib.request.Request(link, None, headers)
    try:
        response = urllib.request.urlopen(
            request, timeout=util.request_timeout(REQUEST_TIMEOUT)
        )
    except Exception as e:
        util.error("request: {} error: {}".format(link, repr(e)))
        return ""
    if response.status == 200:
        resp = response.read().decode("utf-8")
        body = BeautifulSoup(resp, "lxml")
        # 部分文章已改为跳转微信公众号的壳页（约 421 字节，仅含一段
        # window.location.href='https://mp.weixin.qq.com/...' 的脚本），此处选不到正文。
        # 原实现直接取 [0]，遇到这类文章即抛 IndexError 并终止整轮——实测 8 篇中有 1 篇是
        # 壳页，却让另外 7 篇也一并丢失。改为跳过该篇、继续处理其余文章。
        if "mp.weixin.qq.com" in resp and len(resp) < 2000:
            # 2026-11 起列表页顶部固定置顶 3 条会议报名 / 试用推广，全是微信壳页，
            # 不是新闻，跳过即可
            util.info("wechat redirect shell, skipped: {}".format(link))
            return SHELL
        nodes = body.select('.composs-main-content div[style="color: #303a4e;"]')
        if not nodes:
            util.log_action_error("article content not found: {}".format(link))
            return ""
        soup = nodes[0]

        ad_elements = soup.select(".caas-da")
        # 移除这些元素
        for element in ad_elements:
            element.decompose()
        return str(soup).strip()
    else:
        util.error("request: {} error: {}".format(link, response))
        return ""


def run(link):
    data = util.history_posts(filename)
    _articles = data["articles"]
    _links = data["links"]
    insert = False

    request = urllib.request.Request(link, None, headers)
    try:
        response = urllib.request.urlopen(
            request, timeout=util.request_timeout(REQUEST_TIMEOUT)
        )
    except Exception as e:
        util.log_action_error("request error: {}".format(repr(e)))
        return
    if response.status == 200:
        body = response.read().decode("utf-8")
        soup = BeautifulSoup(body, "lxml")
        items = soup.select(".composs-blog-list > .item")
        if not items:
            util.log_action_error("list page parsed, but no article node matched")
            return
        # 原实现只看前 2 条（index > 1 即 break），而列表顶部现在固定是 3 条微信壳页推广，
        # 于是每轮都只碰到壳页、零产出，且只打 util.error 不告警，静默断了 10 多天。
        # 现在壳页不占名额，继续往下找，直到拿到 MAX_POSTS 篇正文。
        new_articles = []
        for item in items:
            if len(new_articles) >= MAX_POSTS or util.out_of_time():
                break
            anchors = item.select(".item-content> h2 > a")
            if not anchors:
                continue
            link = anchors[0]["href"].strip()
            title = anchors[0].text.strip()
            # 置顶推广在列表上的摘要为空，正常文章都有摘要：列表阶段就跳过，省掉一次请求
            summary = item.select_one("p.text-justify")
            if summary is not None and not summary.get_text(strip=True):
                util.info("empty summary (pinned promo), skipped: {}".format(link))
                continue
            # 2026-11-26 起列表顶部固定置顶一篇 11-26 的推广文（有摘要、不是壳页），入库后每轮
            # 一碰到它就 exists → break，后面当天的新文章全被挡住，周产出从约 75 篇掉到 1 篇。
            # 列表上的日期明显早于今天的视为置顶，跳过而不是停下。
            meta = item.select_one(".item-meta-item")
            list_date = meta.get_text(strip=True) if meta else ""
            oldest = (
                datetime.now(timezone(timedelta(hours=8))) - timedelta(days=PINNED_DAYS)
            ).strftime("%Y-%m-%d")
            if list_date and list_date < oldest:
                util.info("stale list date {} (pinned), skipped: {}".format(list_date, link))
                continue
            if link in ",".join(_links):
                util.info("exists link: {}".format(link))
                break
            description = get_detail(link)
            if description is SHELL or description == "":
                continue
            new_articles.append(
                {
                    "title": title,
                    "description": description,
                    "link": link,
                    "pub_date": util.current_time_string(),
                    "source": "bioon",
                    "kind": 1,
                    "language": "zh-CN",
                }
            )
        if new_articles:
            insert = True
            _articles = new_articles + _articles

        if len(_articles) > 0 and insert:
            if len(_articles) > 10:
                _articles = _articles[:10]
            util.write_json_to_file(_articles, filename)
    else:
        util.log_action_error("request error: {}".format(response))


if __name__ == "__main__":
    util.execute_with_timeout(run, base_url)
