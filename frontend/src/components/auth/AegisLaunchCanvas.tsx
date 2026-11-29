"use client";

import { useEffect, useRef } from "react";

const TAU = Math.PI * 2;

const DARK = [
  "112,204,154",
  "77,191,187",
  "195,216,137",
  "150,202,190",
];

const LIGHT = [
  "92,157,113",
  "69,161,151",
  "184,196,126",
  "118,157,140",
];

export default function AegisLaunchCanvas() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const stage = canvas?.closest<HTMLElement>(
      ".aegis-intelligence",
    );
    const context = canvas?.getContext("2d");

    if (!canvas || !stage || !context) return;

    const surface = canvas;
    const root = stage;
    const ctx = context;

    const reduced = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    );

    const systemLight = window.matchMedia(
      "(prefers-color-scheme: light)",
    );

    let width = 0;
    let height = 0;
    let elapsed = 0;
    let previous = 0;
    let frame = 0;

    function isLight() {
      const appearance = root.dataset.appearance;

      return (
        appearance === "light" ||
        (appearance !== "dark" && systemLight.matches)
      );
    }

    function rgba(color: string, alpha: number) {
      return `rgba(${color},${alpha})`;
    }

    function paint() {
      if (!width || !height) return;

      const light = isLight();
      const colors = light ? LIGHT : DARK;
      const t = reduced.matches ? 0 : elapsed;
      const compact = width < 700;

      ctx.clearRect(0, 0, width, height);

      // Flowing fields of luminous color.
      const lights = compact ? 4 : 7;

      for (let i = 0; i < lights; i++) {
        const angle = t * 0.19 + i * TAU / lights;

        const x = width * (
          0.5 + 0.46 * Math.sin(angle)
        );

        const y = height * (
          0.53 + 0.44 * Math.cos(angle * 0.9)
        );

        const radius = Math.max(width, height) * (
          0.28 + 0.07 * Math.sin(t * 0.14 + i)
        );

        const glow = ctx.createRadialGradient(
          x, y, 0,
          x, y, radius,
        );

        const color = colors[i % colors.length];

        glow.addColorStop(
          0,
          rgba(color, light ? 0.28 : 0.32),
        );

        glow.addColorStop(
          0.42,
          rgba(color, light ? 0.13 : 0.16),
        );

        glow.addColorStop(1, rgba(color, 0));

        ctx.fillStyle = glow;
        ctx.fillRect(0, 0, width, height);
      }

      // Layered light ribbons, with a continuously evolving
      // organic wave instead of repeating elliptical rings.
      const bands = compact ? 24 : 48;
      const segments = compact ? 64 : 112;

      const ribbon = ctx.createLinearGradient(
        0, height * 0.35,
        width, height * 0.95,
      );

      ribbon.addColorStop(0, rgba(colors[0], 0));
      ribbon.addColorStop(
        0.22,
        rgba(colors[0], light ? 0.19 : 0.23),
      );
      ribbon.addColorStop(
        0.52,
        rgba(colors[1], light ? 0.23 : 0.31),
      );
      ribbon.addColorStop(
        0.77,
        rgba(colors[2], light ? 0.18 : 0.25),
      );
      ribbon.addColorStop(1, rgba(colors[3], 0));

      ctx.strokeStyle = ribbon;
      ctx.lineCap = "round";

      for (let band = 0; band < bands; band++) {
        const layer = band / (bands - 1);

        ctx.beginPath();

        for (let step = 0; step <= segments; step++) {
          const u = step / segments;

          const x = u * width;

          const envelope = Math.sin(u * Math.PI);

          const y = height * (
            0.79
            - 0.14 * u
            + 0.16 * Math.sin(
              u * 6.2 + t * 0.29 + layer * 0.85
            )
            + 0.08 * Math.cos(u * 10 - t * 0.18)
            + (layer - 0.5) * 0.27 * envelope
          );

          if (step === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }

        ctx.globalAlpha = band % 8 === 0
          ? 0.65
          : 0.7 + layer * 0.3;

        ctx.lineWidth = band % 8 === 0
          ? Math.max(4, height * 0.009)
          : 0.65 + layer * 0.6;

        ctx.stroke();
      }

      ctx.globalAlpha = 1;

      // A second, broader light veil provides depth.
      const veil = ctx.createRadialGradient(
        width * 0.47,
        height * 0.8,
        0,
        width * 0.47,
        height * 0.8,
        width * 0.55,
      );

      veil.addColorStop(
        0,
        rgba(colors[1], light ? 0.08 : 0.11),
      );

      veil.addColorStop(1, rgba(colors[1], 0));

      ctx.fillStyle = veil;
      ctx.fillRect(0, 0, width, height);
    }

    function resize() {
      const rect = surface.getBoundingClientRect();

      width = rect.width;
      height = rect.height;

      if (!width || !height) return;

      const ratio = Math.min(
        window.devicePixelRatio || 1,
        1.5,
        Math.sqrt(2_000_000 / (width * height)),
      );

      surface.width = Math.max(
        1,
        Math.round(width * ratio),
      );

      surface.height = Math.max(
        1,
        Math.round(height * ratio),
      );

      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      paint();
    }

    function canAnimate() {
      return (
        !document.hidden &&
        !reduced.matches &&
        root.dataset.motion !== "paused" &&
        root.dataset.visibility !== "hidden"
      );
    }

    function tick(timestamp: number) {
      frame = 0;

      if (!canAnimate()) return;

      if (!previous) previous = timestamp;

      // Limit rendering to approximately 30 FPS.
      if (timestamp - previous >= 32) {
        elapsed += Math.min(
          timestamp - previous,
          100,
        ) / 1000;

        previous = timestamp;
        paint();
      }

      frame = requestAnimationFrame(tick);
    }

    function sync() {
      cancelAnimationFrame(frame);
      frame = 0;
      previous = 0;

      if (canAnimate()) {
        paint();
        frame = requestAnimationFrame(tick);
      } else if (!document.hidden) {
        paint();
      }
    }

    const resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(surface);

    const stateObserver = new MutationObserver(sync);

    stateObserver.observe(root, {
      attributes: true,
      attributeFilter: [
        "data-motion",
        "data-appearance",
        "data-visibility",
      ],
    });

    document.addEventListener(
      "visibilitychange",
      sync,
    );

    reduced.addEventListener("change", sync);
    systemLight.addEventListener("change", sync);

    resize();
    sync();

    return () => {
      cancelAnimationFrame(frame);
      resizeObserver.disconnect();
      stateObserver.disconnect();

      document.removeEventListener(
        "visibilitychange",
        sync,
      );

      reduced.removeEventListener("change", sync);
      systemLight.removeEventListener("change", sync);
    };
  }, []);

  return (
    <canvas
      ref={ref}
      className="aegis-launch-canvas"
      aria-hidden="true"
    />
  );
}
