import {useEffect, useMemo, useRef, useState} from "react";
import {createRoot} from "react-dom/client";
import {Player} from "@remotion/player";
import {CLOSE_LEAD, EACH, FADE, FPS, MovieBanner, currentIndex} from "./MovieBanner.jsx";

const calm = matchMedia("(prefers-reduced-motion: reduce)");

const Banner = ({films, onSelect}) => {
  const box = useRef(null);
  const [player, setPlayer] = useState(null);
  const [size, setSize] = useState(null);
  const [index, setIndex] = useState(0);
  const [wanted, setWanted] = useState(!calm.matches); // 사용자가 재생을 원하는지
  const [onScreen, setOnScreen] = useState(true);
  const [jump, setJump] = useState(null); // 버튼으로 넘기는 중이면 {from, to}
  const inputProps = useMemo(() => ({films, jump}), [films, jump]);
  const shown = jump ? jump.to : index;

  // 실제 크기를 구성 크기로 써서 휴대폰에서도 글자가 줄어들지 않게 한다
  useEffect(() => {
    const measure = new ResizeObserver(([e]) => {
      const {width, height} = e.contentRect;
      if (width && height) setSize({width: Math.round(width), height: Math.round(height)});
    });
    const watch = new IntersectionObserver(([e]) => setOnScreen(e.isIntersecting));
    measure.observe(box.current);
    watch.observe(box.current);
    return () => {
      measure.disconnect();
      watch.disconnect();
    };
  }, []);

  useEffect(() => {
    if (!player) return;
    const update = (e) => {
      const {frame} = e.detail;
      setIndex(currentIndex(frame, films.length));
      // 전환이 끝나면 원래 순서로 돌아간다
      setJump((j) => (j && frame >= j.to * EACH + FADE + 12 && frame < (j.to + 1) * EACH - CLOSE_LEAD ? null : j));
    };
    player.addEventListener("frameupdate", update);
    return () => player.removeEventListener("frameupdate", update);
  }, [player, films]);

  // 화면 밖에 있을 때는 멈춰서 배터리를 아낀다
  useEffect(() => {
    if (!player) return;
    if (wanted && onScreen) player.play();
    else player.pause();
  }, [player, wanted, onScreen]);

  const move = (step) => {
    const total = films.length * EACH;
    const to = (shown + step + films.length) % films.length;
    if (!wanted) {
      // 멈춰 둔 상태에서는 넘기는 동작 없이 바로 보여준다
      setJump(null);
      player.seekTo(to * EACH + FADE + 12);
      return setIndex(to);
    }
    setJump({from: jump && index !== jump.to ? jump.from : index, to, back: step < 0});
    player.seekTo((to * EACH - CLOSE_LEAD + total) % total);
  };

  return (
    <>
      <div className="b-player" ref={box} aria-hidden="true">
        {size ? (
          <Player
            ref={setPlayer}
            component={MovieBanner}
            inputProps={inputProps}
            durationInFrames={films.length * EACH}
            initialFrame={FADE + 12}
            fps={FPS}
            compositionWidth={size.width}
            compositionHeight={size.height}
            style={{width: "100%", height: "100%"}}
            loop
            initiallyMuted
            controls={false}
            clickToPlay={false}
            doubleClickToFullscreen={false}
            spaceKeyToPlayOrPause={false}
          />
        ) : null}
      </div>
      <div className="b-controls">
        <button type="button" className="b-go" onClick={() => onSelect(films[shown])}>
          스크린에서 보기<span className="b-sr">: {films[shown].title}</span>
        </button>
        <button type="button" onClick={() => move(-1)} aria-label="이전 영화">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg>
        </button>
        <button type="button" onClick={() => setWanted(!wanted)} aria-label={wanted ? "배너 멈추기" : "배너 재생"}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d={wanted ? "M9 6v12M15 6v12" : "M8 5l11 7-11 7z"} /></svg>
        </button>
        <button type="button" onClick={() => move(1)} aria-label="다음 영화">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
        </button>
      </div>
    </>
  );
};

// index.html이 영화 목록을 받으면 이 함수를 부른다
const start = ({films, select}) => {
  const ready = films.filter((f) => f.poster && f.backdrop);
  const pick = (group) => ready.filter((f) => f.group === group).slice(0, 4);
  const couple = pick("couple");
  const family = pick("family");
  // 연인용과 가족용을 번갈아 최대 8편
  const mixed = [0, 1, 2, 3].flatMap((i) => [couple[i], family[i]]).filter(Boolean);
  const root = document.getElementById("banner");
  if (mixed.length < 2) return root.remove();
  for (const f of mixed) {
    new Image().src = f.poster;
    new Image().src = f.backdrop;
  }
  createRoot(root).render(<Banner films={mixed} onSelect={select} />);
};

if (window.cinema) start(window.cinema);
else addEventListener("cinema-ready", () => start(window.cinema), {once: true});
