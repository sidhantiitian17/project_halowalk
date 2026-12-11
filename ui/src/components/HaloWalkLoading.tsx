import React, { useEffect, useRef, useState } from "react";
import outerFrameUrl from "../assets/loading/01-outer-frame.png";
import internalElementsUrl from "../assets/loading/02-internal-elements.png";
import secondaryCirclesUrl from "../assets/loading/03-secondary-circles.png";
import centralModuleUrl from "../assets/loading/04-central-module.png";

export interface HaloWalkLoadingProps {
  /** Called once at t = 7.35s (after the 7.0s mechanical lock) to start a synchronized cross-transition into the dashboard. */
  onReadyToReveal?: () => void;
  /** Called once when the 8-second animation completes (at t = 8.0s). */
  onComplete?: () => void;
  /** Loop the 8-second animation continuously. Defaults to false. */
  loop?: boolean;
  /** Optional extra CSS class for the outer 16:9 container. */
  className?: string;
  /** Optional inline styles for the outer container. */
  style?: React.CSSProperties;
}

const LOGICAL_WIDTH = 1024;
const LOGICAL_HEIGHT = 576;
const DURATION_SEC = 8.0;

const ASSET_URLS = {
  outer: outerFrameUrl,
  internal: internalElementsUrl,
  secondary: secondaryCirclesUrl,
  central: centralModuleUrl,
} as const;

type AssetKey = keyof typeof ASSET_URLS;

const clamp01 = (v: number): number => (v < 0 ? 0 : v > 1 ? 1 : v);
const progress = (t: number, start: number, end: number): number =>
  clamp01((t - start) / (end - start));
const easeOutCubic = (u: number): number => 1 - Math.pow(1 - u, 3);

/**
 * Computes ring rotation angle in radians:
 * constant angular velocity omega (rad/s) until t = 6.0s,
 * smooth linear deceleration on [6.0, 7.0], settling at exactly 0 rad at t = 7.0s.
 */
function ringAngle(t: number, omega: number): number {
  if (t >= 7.0) return 0;
  if (t >= 6.0) {
    const rem = 7.0 - t;
    return -0.5 * omega * rem * rem;
  }
  return -0.5 * omega - omega * (6.0 - t);
}

/**
 * Draws an annular ring slice [rInner, rOuter] centered at (cx, cy) from srcImg,
 * rotated by `angle` radians around (cx, cy).
 */
function drawRingSlice(
  ctx: CanvasRenderingContext2D,
  srcImg: HTMLImageElement,
  cx: number,
  cy: number,
  rInner: number,
  rOuter: number,
  angle: number,
  alpha: number
) {
  if (alpha <= 0.001) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.translate(cx, cy);
  ctx.rotate(angle);
  ctx.beginPath();
  ctx.arc(0, 0, rOuter, 0, Math.PI * 2, false);
  if (rInner > 0) {
    ctx.arc(0, 0, rInner, 0, Math.PI * 2, true);
  }
  ctx.clip("evenodd");
  ctx.drawImage(srcImg, -cx, -cy);
  ctx.restore();
}

/**
 * Draws a rectangular clipped sub-region of `srcImg` with translation and opacity.
 */
function drawClippedRect(
  ctx: CanvasRenderingContext2D,
  srcImg: HTMLImageElement,
  rx: number,
  ry: number,
  rw: number,
  rh: number,
  dx: number,
  dy: number,
  alpha: number
) {
  if (alpha <= 0.001) return;
  ctx.save();
  ctx.globalAlpha *= alpha;
  ctx.translate(dx, dy);
  ctx.beginPath();
  ctx.rect(rx, ry, rw, rh);
  ctx.clip();
  ctx.drawImage(srcImg, 0, 0);
  ctx.restore();
}

/**
 * Renders a single frame of the 8.0-second HALO-WALK loading sequence onto a 1024x576 canvas context.
 */
export function renderHaloWalkFrame(
  ctx: CanvasRenderingContext2D,
  images: Record<AssetKey, HTMLImageElement>,
  t: number
) {
  ctx.clearRect(0, 0, LOGICAL_WIDTH, LOGICAL_HEIGHT);

  // 0.0–1.5s: Outer frame initialization (01-outer-frame.png)
  if (t > 0) {
    const outer = images.outer;

    const uTop = easeOutCubic(progress(t, 0.0, 0.75));
    drawClippedRect(ctx, outer, 120, 0, 784, 90, 0, -40 * (1 - uTop), uTop);

    const uBot = easeOutCubic(progress(t, 0.0, 0.75));
    drawClippedRect(ctx, outer, 120, 486, 784, 90, 0, 40 * (1 - uBot), uBot);

    const uLeft = easeOutCubic(progress(t, 0.15, 0.9));
    drawClippedRect(ctx, outer, 0, 120, 120, 336, -40 * (1 - uLeft), 0, uLeft);

    const uRight = easeOutCubic(progress(t, 0.15, 0.9));
    drawClippedRect(ctx, outer, 904, 120, 120, 336, 40 * (1 - uRight), 0, uRight);

    const uTL = easeOutCubic(progress(t, 0.55, 1.05));
    drawClippedRect(ctx, outer, 0, 0, 120, 120, -16 * (1 - uTL), -16 * (1 - uTL), uTL);

    const uTR = easeOutCubic(progress(t, 0.68, 1.18));
    drawClippedRect(ctx, outer, 904, 0, 120, 120, 16 * (1 - uTR), -16 * (1 - uTR), uTR);

    const uBR = easeOutCubic(progress(t, 0.8, 1.3));
    drawClippedRect(ctx, outer, 904, 456, 120, 120, 16 * (1 - uBR), 16 * (1 - uBR), uBR);

    const uBL = easeOutCubic(progress(t, 0.92, 1.45));
    drawClippedRect(ctx, outer, 0, 456, 120, 120, -16 * (1 - uBL), 16 * (1 - uBL), uBL);
  }

  // 1.5–3.0s: Internal connecting elements (02-internal-elements.png)
  if (t >= 1.5) {
    const internal = images.internal;

    const uIntL = easeOutCubic(progress(t, 1.5, 2.3));
    if (uIntL > 0) {
      drawClippedRect(ctx, internal, 0, 60, 440 * uIntL, 460, 0, 0, Math.min(1, uIntL * 1.6));
    }

    const uIntC = easeOutCubic(progress(t, 1.75, 2.55));
    if (uIntC > 0) {
      const h = 240 * uIntC;
      drawClippedRect(ctx, internal, 440, 50, 245, h, 0, 0, Math.min(1, uIntC * 1.5));
      drawClippedRect(ctx, internal, 440, 526 - h, 245, h, 0, 0, Math.min(1, uIntC * 1.5));
    }

    const uIntBR = easeOutCubic(progress(t, 1.9, 2.65));
    if (uIntBR > 0) {
      const w = 339 * uIntBR;
      drawClippedRect(ctx, internal, 1024 - w, 280, w, 250, 0, 0, Math.min(1, uIntBR * 1.5));
    }

    const uPanelHeader = easeOutCubic(progress(t, 2.05, 2.45));
    drawClippedRect(ctx, internal, 685, 90, 240, 80, 30 * (1 - uPanelHeader), 0, uPanelHeader);

    const uPanelMid = easeOutCubic(progress(t, 2.25, 2.68));
    drawClippedRect(ctx, internal, 685, 170, 240, 42, 30 * (1 - uPanelMid), 0, uPanelMid);

    const uPanelBot = easeOutCubic(progress(t, 2.45, 2.95));
    drawClippedRect(ctx, internal, 685, 212, 240, 68, 30 * (1 - uPanelBot), 0, uPanelBot);
  }

  // 3.0–4.5s: Secondary circular modules (03-secondary-circles.png)
  const sec = images.secondary;
  if (t >= 3.0) {
    const u1 = easeOutCubic(progress(t, 3.0, 3.55));
    drawRingSlice(ctx, sec, 235, 177, 64, 96, ringAngle(t, 0.95), u1);
    drawRingSlice(ctx, sec, 235, 177, 34, 64, ringAngle(t, -1.25), u1);
    drawRingSlice(ctx, sec, 235, 177, 0, 34, ringAngle(t, 0.8), u1);
  }
  if (t >= 3.5) {
    const u2 = easeOutCubic(progress(t, 3.5, 4.05));
    drawRingSlice(ctx, sec, 232, 397, 64, 96, ringAngle(t, -0.95), u2);
    drawRingSlice(ctx, sec, 232, 397, 34, 64, ringAngle(t, 1.25), u2);
    drawRingSlice(ctx, sec, 232, 397, 0, 34, ringAngle(t, -0.8), u2);
  }
  if (t >= 4.0) {
    const u3 = easeOutCubic(progress(t, 4.0, 4.5));
    drawRingSlice(ctx, sec, 792, 397, 64, 96, ringAngle(t, 1.05), u3);
    drawRingSlice(ctx, sec, 792, 397, 34, 64, ringAngle(t, -1.35), u3);
    drawRingSlice(ctx, sec, 792, 397, 0, 34, ringAngle(t, 0.85), u3);
  }

  // 4.5–6.0s: Central loading module (04-central-module.png)
  if (t >= 4.5) {
    const cen = images.central;
    const cx = 511;
    const cy = 289;

    const uCOuter = easeOutCubic(progress(t, 4.5, 5.2));
    drawRingSlice(ctx, cen, cx, cy, 122, 162, ringAngle(t, 0.75), uCOuter);

    const uCMid = easeOutCubic(progress(t, 4.7, 5.45));
    drawRingSlice(ctx, cen, cx, cy, 82, 122, ringAngle(t, -1.05), uCMid);

    const uDiamonds = easeOutCubic(progress(t, 5.1, 5.75));
    if (uDiamonds > 0) {
      ctx.save();
      ctx.globalAlpha *= uDiamonds;
      ctx.beginPath();
      ctx.rect(0, 0, LOGICAL_WIDTH, LOGICAL_HEIGHT);
      ctx.arc(cx, cy, 162, 0, Math.PI * 2, true);
      ctx.clip("evenodd");
      ctx.drawImage(cen, 0, 0);
      ctx.restore();
    }

    // Stationary central core (r <= 82) keeps HALO-WALK and LOADING DASHBOARD intact
    const uTextIn = easeOutCubic(progress(t, 4.8, 5.45));
    if (uTextIn > 0) {
      drawRingSlice(ctx, cen, cx, cy, 0, 82, 0, uTextIn);
    }
  }
}

export const HaloWalkLoading: React.FC<HaloWalkLoadingProps> = ({
  onReadyToReveal,
  onComplete,
  loop = false,
  className = "",
  style,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [ready, setReady] = useState(false);
  const completedRef = useRef(false);
  const revealTriggeredRef = useRef(false);
  const onCompleteRef = useRef(onComplete);
  const onReadyToRevealRef = useRef(onReadyToReveal);
  onCompleteRef.current = onComplete;
  onReadyToRevealRef.current = onReadyToReveal;

  useEffect(() => {
    let cancelled = false;
    const entries = Object.entries(ASSET_URLS) as [AssetKey, string][];
    const loaded: Partial<Record<AssetKey, HTMLImageElement>> = {};
    let count = 0;
    let rafId = 0;

    function startAnimation(imgs: Record<AssetKey, HTMLImageElement>) {
      const startTime = performance.now();
      completedRef.current = false;
      revealTriggeredRef.current = false;

      const tick = (now: number) => {
        if (cancelled) return;
        const elapsed = (now - startTime) / 1000;
        const t = loop ? elapsed % DURATION_SEC : Math.min(elapsed, DURATION_SEC);

        const canvas = canvasRef.current;
        const ctx = canvas?.getContext("2d");
        if (ctx) {
          renderHaloWalkFrame(ctx, imgs, t);
        }

        if (!loop && elapsed >= 7.35 && !revealTriggeredRef.current) {
          revealTriggeredRef.current = true;
          onReadyToRevealRef.current?.();
        }

        if (!loop && elapsed >= DURATION_SEC) {
          if (!completedRef.current) {
            completedRef.current = true;
            onCompleteRef.current?.();
          }
          return;
        }
        rafId = requestAnimationFrame(tick);
      };

      rafId = requestAnimationFrame(tick);
    }

    entries.forEach(([key, url]) => {
      const img = new Image();
      img.onload = () => {
        if (cancelled) return;
        loaded[key] = img;
        count += 1;
        if (count === entries.length) {
          setReady(true);
          startAnimation(loaded as Record<AssetKey, HTMLImageElement>);
        }
      };
      img.src = url;
    });

    return () => {
      cancelled = true;
      cancelAnimationFrame(rafId);
    };
  }, [loop]);

  return (
    <div
      className={className}
      style={{
        position: "relative",
        width: "100%",
        aspectRatio: "16 / 9",
        backgroundColor: "transparent",
        overflow: "hidden",
        ...style,
      }}
    >
      <canvas
        ref={canvasRef}
        width={LOGICAL_WIDTH}
        height={LOGICAL_HEIGHT}
        style={{
          width: "100%",
          height: "100%",
          display: "block",
          opacity: ready ? 1 : 0,
          backgroundColor: "transparent",
        }}
      />
    </div>
  );
};

export default HaloWalkLoading;
