"""크리스마스 영화관 서버. 실행: python server.py (추가 설치 없음)

API 키는 movie-lab/.env에서 읽고, 브라우저로는 절대 보내지 않는다.
"""
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV_FILE = HERE.parent / ".env"
PORT = 8770
KST = timezone(timedelta(hours=9))
IMG = "https://image.tmdb.org/t/p/"

# 영화를 바꾸려면 TMDB 영화 번호(themoviedb.org/movie/번호)를 고치면 된다.
FILMS = {
    "couple": [508, 1581, 2064, 9778, 549053, 258480, 295151, 520172],
    "family": [771, 772, 360920, 5255, 508965, 10719, 9479, 51052],
}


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
        raise ApiError(f".env 파일에 {name}를 넣어 주세요.")
    return value


def fetch(service, url, params):
    # 오류 메시지에 키가 든 URL을 넣지 않는다.
    try:
        with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params), timeout=15) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        reason = "API 키를 확인해 주세요." if e.code == 401 else f"오류 코드 {e.code}"
        raise ApiError(f"{service} 응답 실패: {reason}") from None
    except (OSError, ValueError):
        raise ApiError(f"{service}에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from None


def pick_trailer(videos):
    """한국어 예고편 우선, 없으면 영어. 같은 언어에서는 본예고편과 공식 영상을 먼저."""
    found = [v for v in videos if v["site"] == "YouTube" and v["type"] in ("Trailer", "Teaser")]
    found.sort(key=lambda v: (v["iso_639_1"] != "ko", v["type"] != "Trailer", not v["official"]))
    return found[0]["key"] if found else None


def load_film(film_id):
    d = fetch("TMDB", f"https://api.themoviedb.org/3/movie/{film_id}", {
        "api_key": get_key("TMDB_API_KEY"),
        "language": "ko-KR",
        "append_to_response": "videos,watch/providers",
        "include_video_language": "ko,en",
    })
    kr = d["watch/providers"]["results"].get("KR", {})

    def names(kind):
        # "Netflix Standard with Ads"는 Netflix와 겹치므로 뺀다.
        return [p["provider_name"] for p in kr.get(kind, []) if "with Ads" not in p["provider_name"]]

    return {
        "id": d["id"],
        "title": d["title"],
        "year": (d.get("release_date") or "")[:4],
        "runtime": d.get("runtime") or None,
        "rating": round(d["vote_average"], 1) if d.get("vote_count") else None,
        "overview": d.get("overview") or "",
        "poster": f"{IMG}w342{d['poster_path']}" if d.get("poster_path") else None,
        "backdrop": f"{IMG}w1280{d['backdrop_path']}" if d.get("backdrop_path") else None,
        "trailer": pick_trailer(d["videos"]["results"]),
        "stream": names("flatrate"),
        "rent": sorted(set(names("rent") + names("buy"))),
    }


def load_films():
    ids = [(group, i) for group, group_ids in FILMS.items() for i in group_ids]
    errors = []

    def one(item):
        try:
            return {"group": item[0], **load_film(item[1])}
        except ApiError as e:
            errors.append(e)

    with ThreadPoolExecutor(6) as pool:
        films = [f for f in pool.map(one, ids) if f]
    if not films:
        raise errors[0]
    return {"films": films}, not errors


def load_boxoffice():
    today = datetime.now(KST).date()
    for back in (1, 2):  # 새벽에는 어제 집계가 아직 없을 수 있다
        day = today - timedelta(days=back)
        data = fetch("KOBIS", "https://www.kobis.or.kr/kobisopenapi/webservice/rest/boxoffice/searchDailyBoxOfficeList.json",
                     {"key": get_key("KOBIS_API_KEY"), "targetDt": day.strftime("%Y%m%d")})
        if "faultInfo" in data:  # KOBIS는 오류도 HTTP 200으로 준다
            raise ApiError(f"KOBIS 응답 실패: {data['faultInfo'].get('message')}")
        rows = data["boxOfficeResult"]["dailyBoxOfficeList"]
        if rows:
            return {"date": day.isoformat(), "movies": [{
                "rank": int(r["rank"]),
                "title": r["movieNm"],
                "open": r["openDt"].strip(),
                "audience": int(r["audiCnt"]),
                "sales": int(r["salesAmt"]),
            } for r in rows]}, True
    raise ApiError("KOBIS에 아직 집계된 순위가 없습니다.")


BOOKING_URL = "https://www.kobis.or.kr/kobis/business/stat/boxs/findRealTicketList.do"


booked = {}  # KOBIS 영화 코드 -> 마지막으로 확인한 예매 정보


def load_booking():
    """실시간 예매율 상위 10편. 오픈 API에 없는 값이라 KOBIS 공개 통계 페이지의 표를 읽는다."""
    try:
        with urllib.request.urlopen(BOOKING_URL, b"loadEnd=0&dmlMode=search&allMovieYn=Y", timeout=15) as r:
            page = r.read().decode("utf-8", "replace")
    except OSError:
        raise ApiError("KOBIS 예매율에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from None
    movies = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) == 8 and cells[0].isdigit() and re.fullmatch(r"[\d.]+%", cells[3]):
            code = re.search(r"mstView\('movie','(\w+)'\)", row)
            dates = re.findall(r"\d{4}-\d\d-\d\d", cells[2])
            movies.append({"code": code[1] if code else None, "open": dates[-1] if dates else None,  # 재개봉작은 맨 뒤가 첫 개봉일
                           "rank": int(cells[0]), "title": cells[1],
                           "rate": float(cells[3][:-1]), "booked": int(cells[6].replace(",", ""))})
    if not movies:
        raise ApiError("KOBIS에서 예매율을 읽지 못했습니다. 잠시 뒤 다시 열어 주세요.")
    booked.update({m["code"]: m for m in movies if m["code"]})
    at = re.search(r"조회일시\s*:\s*([\d/]+ [\d:]+)", page)
    return {"at": at[1] if at else None, "movies": movies[:10]}, True


def find_tmdb(title, opened):
    """제목이 같은 영화만 고른다. 여러 편이면 개봉 연도가 가까운 쪽. 없으면 None."""
    def plain(t):
        return re.sub(r"\W", "", t).lower()

    found = fetch("TMDB", "https://api.themoviedb.org/3/search/movie", {
        "api_key": get_key("TMDB_API_KEY"), "language": "ko-KR", "region": "KR", "query": title})["results"]
    same = [m for m in found if plain(title) in (plain(m["title"]), plain(m["original_title"]))]
    year = int((opened or "0")[:4])
    same.sort(key=lambda m: abs(int((m.get("release_date") or "0")[:4] or 0) - year))
    return same[0]["id"] if same else None


def load_movie(code):
    """예매 순위에 있는 영화 한 편의 상세 정보."""
    cached("/api/booking")
    if code not in booked:
        return None
    movie = dict(booked[code])
    film_id = find_tmdb(movie["title"], movie["open"])
    if not film_id:
        return movie  # TMDB에 없으면 KOBIS 정보만 보여준다
    d = fetch("TMDB", f"https://api.themoviedb.org/3/movie/{film_id}", {
        "api_key": get_key("TMDB_API_KEY"), "language": "ko-KR",
        "append_to_response": "videos,credits,release_dates", "include_video_language": "ko,en"})
    grades = [x["certification"] for c in d["release_dates"]["results"] if c["iso_3166_1"] == "KR"
              for x in c["release_dates"] if x["certification"]]

    def img(size, path):
        return f"{IMG}{size}{path}" if path else None

    return {**movie,
            "original": d["original_title"] if d["original_title"] != movie["title"] else None,
            "tagline": d.get("tagline") or None,
            "overview": d.get("overview") or "",
            "runtime": d.get("runtime") or None,
            "rating": round(d["vote_average"], 1) if d.get("vote_count") else None,
            "grade": grades[0] if grades else None,
            "genres": [g["name"] for g in d["genres"]],
            "directors": [c["name"] for c in d["credits"]["crew"] if c["job"] == "Director"],
            "cast": [{"name": c["name"], "role": c["character"], "photo": img("w185", c["profile_path"])}
                     for c in d["credits"]["cast"][:8]],
            "poster": img("w780", d.get("poster_path")),
            "backdrop": img("w1280", d.get("backdrop_path")),
            "trailer": pick_trailer(d["videos"]["results"])}


ROUTES = {"/api/films": (load_films, 6 * 3600), "/api/boxoffice": (load_boxoffice, 1800), "/api/booking": (load_booking, 600)}
# 3D 차트 라이브러리 (npm install로 설치)
VENDOR = {
    "/vendor/echarts.js": HERE / "node_modules/echarts/dist/echarts.min.js",
    "/vendor/echarts-gl.js": HERE / "node_modules/echarts-gl/dist/echarts-gl.min.js",
}
cache = {}
locks = {path: threading.Lock() for path in ROUTES}


def cached(path):
    loader, ttl = ROUTES[path]
    with locks[path]:
        hit = cache.get(path)
        if hit and time.monotonic() < hit[0]:
            return hit[1]
        data, complete = loader()
        if complete:  # 일부만 받아온 결과는 저장하지 않는다
            cache[path] = (time.monotonic() + ttl, data)
        return data


details = {}


def cached_movie(code):
    hit = details.get(code)
    if hit and time.monotonic() < hit[0]:
        return hit[1]
    data = load_movie(code)
    if data:
        details[code] = (time.monotonic() + 600, data)
    return data


class Handler(BaseHTTPRequestHandler):
    # 두 페이지, paper.css, art 그림, banner.js, 차트 라이브러리와 API만 응답한다. 다른 파일(.env 등)은 제공하지 않는다.
    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self.reply(200, "text/html", (HERE / "index.html").read_bytes())
        elif path == "/movie":
            self.reply(200, "text/html", (HERE / "movie.html").read_bytes())
        elif re.fullmatch(r"/art/[a-z]+\.svg", path) and (HERE / path[1:]).exists():
            self.reply(200, "image/svg+xml", (HERE / path[1:]).read_bytes())
        elif path == "/paper.css":
            self.reply(200, "text/css", (HERE / "paper.css").read_bytes())
        elif path == "/banner.js" and (HERE / "banner.js").exists():
            self.reply(200, "text/javascript", (HERE / "banner.js").read_bytes())
        elif path in VENDOR and VENDOR[path].exists():
            self.reply(200, "text/javascript", VENDOR[path].read_bytes())
        elif path in ROUTES or path == "/api/movie":
            try:
                if path in ROUTES:
                    status, body = 200, cached(path)
                else:
                    code = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("code", [""])[0]
                    status, body = 200, cached_movie(code)
                    if not body:
                        status, body = 404, {"error": "지금 예매 순위에 없는 영화입니다. 예매 순위에서 다시 골라 주세요."}
            except ApiError as e:
                status, body = 502, {"error": str(e)}
            except Exception as e:
                print(f"{path}: {type(e).__name__}", file=sys.stderr)
                status, body = 500, {"error": "받아온 자료를 처리하지 못했습니다."}
            self.reply(status, "application/json", json.dumps(body, ensure_ascii=False).encode())
        else:
            self.reply(404, "text/plain", b"Not found")

    def reply(self, status, kind, body):
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # Windows에서 같은 포트가 두 번 열리는 것을 막는다
    daemon_threads = True


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    url = f"http://127.0.0.1:{PORT}/"
    try:
        server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        sys.exit(f"Port {PORT} is already in use. Open {url}")
    print(f"크리스마스 영화관: {url}\n끝내려면 Ctrl+C", flush=True)
    if "--no-open" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
