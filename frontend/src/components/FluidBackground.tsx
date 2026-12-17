import { useEffect, useRef } from "react";

/** Full-screen dot field. Waves flow across it and dots bend away from the pointer. */
export default function FluidBackground() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const cv = ref.current!;
    const ctx = cv.getContext("2d")!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const S = 30;
    let w = 0, h = 0, raf = 0, last = 0;
    const m = { x: -9999, y: -9999, tx: -9999, ty: -9999 };

    const resize = () => {
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      w = window.innerWidth;
      h = window.innerHeight;
      cv.width = w * dpr;
      cv.height = h * dpr;
      cv.style.width = w + "px";
      cv.style.height = h + "px";
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (reduce) draw(0);
    };
    const onMove = (e: PointerEvent) => {
      m.tx = e.clientX;
      m.ty = e.clientY;
    };

    function draw(t: number) {
      if (!reduce) raf = requestAnimationFrame(draw);
      if (!reduce && (document.hidden || t - last < 33)) return;
      last = t;
      m.x += (m.tx - m.x) * 0.12;
      m.y += (m.ty - m.y) * 0.12;
      ctx.clearRect(0, 0, w, h);
      const time = t / 1000;
      for (let y = S / 2; y < h; y += S) {
        for (let x = S / 2; x < w; x += S) {
          const wave = Math.sin(x * 0.008 + time * 0.7) + Math.cos(y * 0.011 - time * 0.5) + Math.sin((x + y) * 0.006 + time * 0.4);
          const n = (wave + 3) / 6;
          let a = 0.04 + n * 0.17;
          let r = 0.7 + n * 0.9;
          let px = x, py = y;
          const dx = x - m.x, dy = y - m.y;
          const d2 = dx * dx + dy * dy;
          if (d2 < 45000) {
            const d = Math.sqrt(d2) || 1;
            const k = 1 - d / 212;
            r += k * 2.2;
            a += k * 0.5;
            px += (dx / d) * k * 12;
            py += (dy / d) * k * 12;
          }
          ctx.fillStyle = `rgba(224,160,106,${a.toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(px, py, r, 0, 6.283);
          ctx.fill();
        }
      }
    }

    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", onMove);
    if (!reduce) raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onMove);
    };
  }, []);

  return (
    <>
      <div className="blobs" aria-hidden>
        <i className="blob b1" />
        <i className="blob b2" />
        <i className="blob b3" />
      </div>
      <canvas ref={ref} className="dotfield" aria-hidden />
    </>
  );
}
