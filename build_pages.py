"""깃허브 페이지용 정적 사이트를 dist 폴더에 만든다. 실행: python build_pages.py

깃허브 페이지는 server.py를 실행할 수 없으므로, 영화 자료를 지금 받아 파일로 저장한다.
API 키는 결과물에 넣지 않으며, 끝에서 한 번 더 검사한다.
"""
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CINEMA = ROOT / "christmas-cinema"
DIST = ROOT / "dist"
OUT = DIST / "christmas-cinema"
sys.dont_write_bytecode = True
sys.path.insert(0, str(CINEMA))
import server  # noqa: E402

PAGES = [
    ("christmas-cinema", "크리스마스 영화관", "예매 순위, 추천 영화, 박스오피스"),
    ("doomsday", "어벤져스: 둠스데이", "줄거리, 예고편, 국내 관객 수"),
    ("santa-top5", "산타 가수 톱 5", "크리스마스 무대 영상"),
    ("christmas-15s", "크리스마스 댄스 7초", "공식 안무 영상 이어 보기"),
]


def swap(text, pairs):
    for old, new in pairs:
        if old not in text:
            sys.exit(f"바꿀 글자를 찾지 못했습니다: {old}")
        text = text.replace(old, new)
    return text


def write_json(name, data):
    path = OUT / "api" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def build():
    if DIST.exists():
        shutil.rmtree(DIST)
    OUT.mkdir(parents=True)

    films, complete = server.load_films()
    if not complete:
        sys.exit("영화 자료를 일부만 받았습니다. 잠시 뒤 다시 실행해 주세요.")
    booking = server.cached("/api/booking")
    write_json("films.json", films)
    write_json("booking.json", booking)
    write_json("boxoffice.json", server.load_boxoffice()[0])
    codes = [m["code"] for m in booking["movies"] if m["code"]]
    with ThreadPoolExecutor(5) as pool:
        for code, movie in zip(codes, pool.map(server.load_movie, codes)):
            write_json(f"movie/{code}.json", movie)

    offline = ("서버에 연결하지 못했습니다. start.bat이 실행 중인지 확인해 주세요.", "자료를 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.")
    css = ('href="/paper.css"', 'href="paper.css"')
    index = swap((CINEMA / "index.html").read_text(encoding="utf-8"), [
        css, offline, ("url(/art/", "url(art/"), ('"/vendor/', '"vendor/'), ("`/movie?code=", "`movie.html?code="),
        ('"/api/films"', '"api/films.json"'), ('"/api/booking"', '"api/booking.json"'), ('"/api/boxoffice"', '"api/boxoffice.json"'),
        ("KOBIS 실시간 예매율", "KOBIS 예매율")])
    movie = swap((CINEMA / "movie.html").read_text(encoding="utf-8"), [
        css, offline, ('"/#booking"', '"./#booking"'), ('href="/"', 'href="./"'), ("`/movie?code=", "`movie.html?code="),
        ('"/api/booking"', '"api/booking.json"'), ("`/api/movie?code=${encodeURIComponent(code)}`", "`api/movie/${encodeURIComponent(code)}.json`"),
        ("  const d=await r.json();", '  if(r.status===404)throw Error("지금 예매 순위에 없는 영화입니다. 예매 순위에서 다시 골라 주세요.");\n  const d=await r.json();')])
    (OUT / "index.html").write_text(index, encoding="utf-8")
    (OUT / "movie.html").write_text(movie, encoding="utf-8")
    (OUT / "paper.css").write_text(swap((CINEMA / "paper.css").read_text(encoding="utf-8"), [("url(/art/", "url(art/")]), encoding="utf-8")
    shutil.copy(CINEMA / "banner.js", OUT)
    shutil.copytree(CINEMA / "art", OUT / "art")
    (OUT / "vendor").mkdir()
    for url, path in server.VENDOR.items():
        shutil.copy(path, OUT / url[1:])

    for name, source in [("doomsday", "site"), ("santa-top5", "santa-top5/site"), ("christmas-15s", "christmas-15s/site")]:
        shutil.copytree(ROOT / source, DIST / name)

    items = "\n".join(f'    <li><a href="{n}/"><strong>{t}</strong><span>{d}</span></a></li>' for n, t, d in PAGES)
    (DIST / "index.html").write_text(f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>영화 페이지 모음</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Gowun+Batang&family=Song+Myung&display=swap">
<link rel="stylesheet" href="christmas-cinema/paper.css">
<style>
main{{max-width:760px;margin:auto;padding:12vh var(--gut) 40px}}
h1{{font-size:clamp(2.2rem,6vw,3.4rem);text-align:center;margin-bottom:44px}}
ul{{border-top:1px solid var(--line)}}
li{{border-bottom:1px solid var(--line)}}
li a{{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:2px 20px;padding:20px 8px;color:var(--ink);text-decoration:none;transition:padding .25s,background .25s}}
li a:hover{{padding-left:18px;background:#fffcf4b3}}
strong{{font:400 1.6rem/1.3 var(--display)}}
span{{color:var(--ink-2)}}
</style>
</head>
<body>
<main>
  <h1>영화 페이지 모음</h1>
  <ul>
{items}
  </ul>
</main>
</body>
</html>
""", encoding="utf-8")
    (DIST / ".nojekyll").touch()

    keys = [server.get_key(k).encode() for k in ("TMDB_API_KEY", "KOBIS_API_KEY")]
    files = [p for p in DIST.rglob("*") if p.is_file()]
    if any(k in p.read_bytes() for p in files for k in keys):
        shutil.rmtree(DIST)
        sys.exit("결과물에서 API 키가 발견되어 삭제했습니다.")
    print(f"완료: 파일 {len(files)}개, 예매율 기준 {booking['at']}, API 키 없음")


if __name__ == "__main__":
    build()
