"""KOBIS 박스오피스 + TMDB 영화 정보 조회 (표준 라이브러리만 사용). 결과는 JSON."""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[4] / ".env"  # movie-lab/.env
KOBIS = "https://www.kobis.or.kr/kobisopenapi/webservice/rest/boxoffice/"
TMDB = "https://api.themoviedb.org/3/"
IMG = "https://image.tmdb.org/t/p/w500"
KST = timezone(timedelta(hours=9))


class ApiError(Exception):
    pass


def get_key(name):
    value = os.environ.get(name, "")
    if not value and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip() == name:
                value = v.strip().strip("\"'")
    if not value or not value.isascii():
        raise ApiError(f"{name}가 설정되지 않았습니다: {ENV_FILE}")
    return value


def fetch(service, url, params):
    # 오류 메시지에 키가 든 URL을 절대 넣지 않는다.
    try:
        with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params), timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        hint = {401: " (API 키 확인 필요)", 404: " (해당 자료 없음)", 429: " (호출 한도 초과)"}
        raise ApiError(f"{service} HTTP {e.code}{hint.get(e.code, '')}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ApiError(f"{service} 연결 실패: {getattr(e, 'reason', e)}") from None
    except ValueError:
        raise ApiError(f"{service} 응답을 해석할 수 없습니다") from None


def tmdb(path, **params):
    return fetch("TMDB", TMDB + path,
                 {"api_key": get_key("TMDB_API_KEY"), "language": "ko-KR", **params})


def kobis(path, **params):
    data = fetch("KOBIS", KOBIS + path, {"key": get_key("KOBIS_API_KEY"), **params})
    if "faultInfo" in data:  # KOBIS는 오류도 HTTP 200으로 준다
        raise ApiError(f"KOBIS: {data['faultInfo'].get('message')}")
    return data["boxOfficeResult"]


def summary(m):
    return {
        "tmdb_id": m["id"],
        "title": m.get("title"),
        "original_title": m.get("original_title"),
        "release_date": m.get("release_date") or None,
        "rating": round(m.get("vote_average") or 0, 1) if m.get("vote_count") else None,
        "votes": m.get("vote_count", 0),
        "overview": m.get("overview") or None,
        "poster": IMG + m["poster_path"] if m.get("poster_path") else None,
        "url": f"https://www.themoviedb.org/movie/{m['id']}?language=ko-KR",
    }


def norm(s):
    return re.sub(r"[\W_]+", "", s or "").lower()


def match(title, open_date):
    """KOBIS 제목을 TMDB 영화와 연결. 제목이 정확히 같고 개봉일이 1년 이내여야 exact."""
    results = tmdb("search/movie", query=title)["results"]
    if not results:
        return None

    def gap(m):
        try:
            return abs((date.fromisoformat(m["release_date"]) - date.fromisoformat(open_date)).days)
        except (KeyError, TypeError, ValueError):
            return 99999

    def same(m):
        return norm(title) in (norm(m.get("title")), norm(m.get("original_title")))

    best = min(results, key=lambda m: (not same(m), gap(m)))
    return {"match": "exact" if same(best) and gap(best) <= 366 else "uncertain", **summary(best)}


def cmd_boxoffice(a):
    yesterday = datetime.now(KST).date() - timedelta(days=1)
    target = a.date or (yesterday if a.period == "daily" else yesterday - timedelta(days=6))
    if target > yesterday:
        raise ApiError("박스오피스는 어제 날짜까지만 조회할 수 있습니다")
    params = {"targetDt": target.strftime("%Y%m%d"), "itemPerPage": a.limit}
    if a.period == "daily":
        res = kobis("searchDailyBoxOfficeList.json", **params)
        rows = res["dailyBoxOfficeList"]
    else:
        params["weekGb"] = "0" if a.period == "weekly" else "1"
        res = kobis("searchWeeklyBoxOfficeList.json", **params)
        rows = res["weeklyBoxOfficeList"]

    movies = [{
        "rank": int(r["rank"]),
        "rank_change": int(r["rankInten"]),
        "new": r["rankOldAndNew"] == "NEW",
        "title": r["movieNm"],
        "open_date": r["openDt"].strip() or None,
        "audience": int(r["audiCnt"]),
        "audience_total": int(r["audiAcc"]),
        "sales_share_pct": float(r["salesShare"]),
        "screens": int(r["scrnCnt"]),
    } for r in rows]
    out = {"type": res["boxofficeType"], "range": res["showRange"], "movies": movies}

    if not a.no_tmdb and movies:
        try:
            with ThreadPoolExecutor(5) as pool:
                found = list(pool.map(lambda m: match(m["title"], m["open_date"]), movies))
            for m, t in zip(movies, found):
                m["tmdb"] = t
        except ApiError as e:  # TMDB가 실패해도 순위는 돌려준다
            out["tmdb_error"] = str(e)
    return out


def cmd_search(a):
    params = {"query": a.title}
    if a.year:
        params["year"] = a.year
    data = tmdb("search/movie", **params)
    return {"total": data["total_results"], "movies": [summary(m) for m in data["results"][:a.limit]]}


def cmd_detail(a):
    m = tmdb(f"movie/{a.id}", append_to_response="credits,watch/providers")
    kr = m.get("watch/providers", {}).get("results", {}).get("KR", {})
    return {
        **summary(m),
        "tagline": m.get("tagline") or None,
        "runtime_min": m.get("runtime") or None,
        "genres": [g["name"] for g in m["genres"]],
        "directors": [c["name"] for c in m["credits"]["crew"] if c["job"] == "Director"],
        "cast": [{"name": c["name"], "character": c.get("character")} for c in m["credits"]["cast"][:8]],
        "watch_kr": {k: [p["provider_name"] for p in kr[k]]
                     for k in ("flatrate", "free", "ads", "rent", "buy") if k in kr},
    }


def cmd_recommend(a):
    data = tmdb(f"movie/{a.id}/recommendations")
    return {"movies": [summary(m) for m in data["results"][:a.limit]]}


def limit(s):
    n = int(s)
    if not 1 <= n <= 10:
        raise argparse.ArgumentTypeError("1~10 사이여야 합니다")
    return n


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(required=True)

    b = sub.add_parser("boxoffice", help="국내 박스오피스")
    b.add_argument("--period", choices=["daily", "weekly", "weekend"], default="daily")
    b.add_argument("--date", type=date.fromisoformat, help="YYYY-MM-DD")
    b.add_argument("--no-tmdb", action="store_true", help="순위만 조회")
    b.set_defaults(func=cmd_boxoffice)

    s = sub.add_parser("search", help="제목으로 영화 검색")
    s.add_argument("title")
    s.add_argument("--year", type=int)
    s.set_defaults(func=cmd_search)

    d = sub.add_parser("detail", help="상세 정보")
    d.add_argument("id", type=int)
    d.set_defaults(func=cmd_detail)

    r = sub.add_parser("recommend", help="비슷한 영화 추천")
    r.add_argument("id", type=int)
    r.set_defaults(func=cmd_recommend)

    for x, n in ((b, 10), (s, 5), (r, 5)):
        x.add_argument("--limit", type=limit, default=n)

    a = p.parse_args()
    try:
        print(json.dumps(a.func(a), ensure_ascii=False, indent=2))
    except ApiError as e:
        print(f"오류: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
