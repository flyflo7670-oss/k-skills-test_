---
name: movie-info
description: 국내 박스오피스 순위·관객 수(영화진흥위원회 KOBIS)와 영화 줄거리·평점·출연진·포스터·국내 OTT·비슷한 영화 추천(TMDB)을 조회한다. "오늘 박스오피스", "요즘 볼만한 영화", "이 영화 어때", "누가 나와", "어디서 볼 수 있어", "비슷한 영화 추천" 같은 요청에 사용한다.
---

# 영화 정보 조회

이 스킬 폴더의 `scripts/movie.py`를 실행한다. 결과는 JSON이다. 추가 설치는 필요 없다.

```bash
python "<스킬 폴더>/scripts/movie.py" boxoffice                      # 어제 일별 순위 + TMDB 정보
python "<스킬 폴더>/scripts/movie.py" boxoffice --date 2026-12-20 --limit 5
python "<스킬 폴더>/scripts/movie.py" boxoffice --period weekend     # weekly=월~일, weekend=금~일
python "<스킬 폴더>/scripts/movie.py" boxoffice --no-tmdb            # 순위만 빠르게
python "<스킬 폴더>/scripts/movie.py" search "기생충" --year 2019
python "<스킬 폴더>/scripts/movie.py" detail <tmdb_id>               # 감독·출연·상영시간·국내 OTT
python "<스킬 폴더>/scripts/movie.py" recommend <tmdb_id>
```

상세 정보와 추천은 `search`로 `tmdb_id`를 먼저 찾는다. 동명 영화가 여럿이면 개봉연도로 구분하고, 그래도 모호하면 사용자에게 묻는다.

## 답변 규칙

- 박스오피스는 어제까지만 집계된다. "오늘 순위"를 물으면 어제 기준임을 밝히고 기준 날짜(`range`)를 적는다.
- `--period weekly/weekend`에서 날짜를 생략하면 가장 최근에 끝난 주를 조회한다.
- `tmdb.match`가 `uncertain`이면 다른 영화일 수 있다. 제목과 개봉일을 비교해 같은 영화일 때만 쓰고, 아니면 TMDB 정보를 뺀다.
- 평점은 TMDB 이용자 평점(10점 만점)이다. `votes`가 적으면(대략 50 미만) 참고용이라고 알린다. `rating`이 null이면 "평점 없음"으로 쓴다.
- 값이 null이거나 비어 있으면 없다고 말하고 기억으로 채우지 않는다. 줄거리의 결말은 묻지 않는 한 밝히지 않는다.
- `watch_kr`: flatrate=구독, free=무료, ads=광고 포함 무료, rent=대여, buy=구매. OTT 정보의 출처는 JustWatch로 적는다.
- 순위는 표로, 영화 한 편은 짧은 소개로 정리한다. 출처(KOBIS, TMDB)를 끝에 적는다.

## 키

`movie-lab/.env`의 `TMDB_API_KEY`, `KOBIS_API_KEY`를 스크립트가 직접 읽는다. `.env` 내용이나 키 값을 출력하지 않는다.
