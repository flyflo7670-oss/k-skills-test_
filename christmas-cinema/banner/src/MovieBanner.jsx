import {AbsoluteFill, Easing, Img, interpolate, useCurrentFrame, useVideoConfig} from "remotion";

export const FPS = 30;
export const EACH = 160; // 영화 한 편이 차지하는 시간
export const FADE = 38; // 책장이 넘어가는 시간(약 1.3초)
export const CLOSE_LEAD = 2; // 버튼으로 넘길 때 책장이 움직이기 직전으로 건너뛰는 여유

const clamp = {extrapolateLeft: "clamp", extrapolateRight: "clamp"};

// 책장이 절반 넘어간 시점부터 새 영화를 현재 영화로 본다
export const currentIndex = (frame, count) => {
  const total = count * EACH;
  return Math.floor(((frame - FADE / 2 + total) % total) / EACH);
};

// 앞쪽 면: 물감이 번진 듯한 영화 장면
const Scene = ({film, zoom}) => (
  <div className="s-page s-scene">
    <div className="s-wash">
      <Img src={film.backdrop} alt="" style={{transform: `scale(${zoom})`}} />
    </div>
  </div>
);

// 뒤쪽 면: 포스터와 소개
const Notes = ({film}) => (
  <div className="s-page s-notes">
    <div className="s-poster"><Img src={film.poster} alt="" /></div>
    <div className="s-text">
      <div className="b-title s-title">{film.title}</div>
      <div className="s-facts">
        <span>{film.year}년</span>
        {film.rating ? <span>평점 {film.rating.toFixed(1)}</span> : null}
      </div>
      <div className="s-plot">{film.overview}</div>
      <div className="s-seal">{film.group === "couple" ? "연인" : "가족"}</div>
    </div>
  </div>
);

// jump: 버튼으로 넘길 때 {from, to, back}. to 바로 앞자리에 지금 보던 영화를 대신 세운다
export const MovieBanner = ({films, jump}) => {
  const frame = useCurrentFrame();
  const {width} = useVideoConfig();
  const count = films.length;
  const slot = Math.floor(frame / EACH) % count;
  const local = frame % EACH;
  const at = (i) => (jump && i === (jump.to - 1 + count) % count ? films[jump.from] : films[i]);
  const now = at(slot);
  const old = at((slot - 1 + count) % count);
  const turn = interpolate(local, [0, FADE], [0, 1], {...clamp, easing: Easing.bezier(0.45, 0, 0.2, 1)});
  const back = Boolean(jump?.back && slot === jump.to);
  const zoomNow = interpolate(local, [0, EACH], [1.02, 1.09]);
  // 좁은 화면에서는 위아래로 넘기는 수첩, 넓은 화면에서는 좌우로 넘기는 책
  const tall = width < 700;
  const half = back ? 1 - turn : turn;
  const angle = half * 180;
  const [first, second] = back ? [now, old] : [old, now];
  const zoom = (film) => (film === now ? zoomNow : 1.09);
  const turning = turn < 1;
  return (
    <AbsoluteFill className={tall ? "s-book s-tall" : "s-book"}>
      <div className="s-half s-first"><Scene film={turning ? first : now} zoom={zoom(turning ? first : now)} /></div>
      <div className="s-half s-second"><Notes film={turning ? second : now} /></div>
      {turning ? (
        <div className="s-half s-second s-leaf" style={{transform: tall ? `rotateX(${angle}deg)` : `rotateY(${-angle}deg)`}}>
          <div className="s-face"><Notes film={first} /><i style={{opacity: Math.sin(half * Math.PI) * 0.35}} /></div>
          <div className="s-face s-back"><Scene film={second} zoom={zoom(second)} /><i style={{opacity: Math.sin(half * Math.PI) * 0.25}} /></div>
        </div>
      ) : null}
      <div className="s-spine" />
    </AbsoluteFill>
  );
};
