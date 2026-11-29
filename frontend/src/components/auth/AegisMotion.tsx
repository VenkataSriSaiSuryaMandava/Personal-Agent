"use client";

import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";

type Particle = {
  angle: number;
  depth: number;
  size: number;
  index: number;
};

export default function AegisMotion() {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [paused, setPaused] = useState(false);
  const motionTime = useRef(0);
  const [chapter, setChapter] = useState(0);

  useEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");

    if (!element || !context) return;

    const reduced = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    );

    const light = window.matchMedia(
      "(prefers-color-scheme: light)",
    );

    let width = 1;
    let height = 1;
    let frame = 0;
    let previous = 0;
    let elapsed = motionTime.current;
    let visible = true;
    let currentChapter = Math.floor(elapsed / 10) % 4;
    let pointerX = 0;
    let pointerY = 0;
    let targetX = 0;
    let targetY = 0;

    const particles: Particle[] =
      Array.from({ length: 960 }, (_, index) => ({
        angle: index * 2.399963,
        depth: (Math.sin(index * 127.1) + 1) / 2,
        size: 0.28 + (index % 11) / 15,
        index: index / 960,
      }));

    function position(
      particle: Particle,
      scene: number,
      time: number,
    ): [number, number] {
      const t = particle.index;
      const depth = particle.depth;
      const spread = depth - 0.5;
      const phase = time * 0.12;
      const angle = particle.angle;
      const branch = Math.sin(angle) > 0 ? 1 : -1;
      const x = (t - 0.5) * width * 1.20;

      if (scene === 0) {
        const convergence = 0.25 + Math.abs(t - 0.56);

        return [
          x,
          height * (
            0.20 * Math.sin(t * 8 - phase)
            - 0.12 * t
            + spread * convergence * 0.72
          ),
        ];
      }

      if (scene === 1) {
        return [
          x,
          height * (
            branch * 0.19 * Math.sin(t * 8 + phase)
            + spread * 0.20
          ),
        ];
      }

      if (scene === 2) {
        const lane = Math.floor(depth * 4) - 1.5;

        return [
          x,
          height * (
            lane * 0.12 * Math.sin(t * Math.PI)
            + 0.15 * Math.sin(t * 9 - phase)
            + Math.sin(angle) * 0.055
          ),
        ];
      }

      return [
        x * 0.92 + Math.cos(angle) * width * 0.06,
        height * (
          0.11 * Math.cos(t * 9 + phase)
          + spread * 0.22
        ),
      ];
    }

    function paint(time: number) {
      if (!context) return;

      context.clearRect(0, 0, width, height);

      const isLight = light.matches;

      for (let index = 0; index < 5; index++) {
        const x = width * (
          0.5 + 0.55 *
          Math.sin(time * 0.09 + index * 1.2)
        );

        const y = height * (
          0.5 + 0.55 *
          Math.cos(time * 0.07 + index * 1.7)
        );

        const radius = Math.max(width, height) *
          (0.43 + index * 0.035);

        const glow = context.createRadialGradient(
          x, y, 0, x, y, radius,
        );

        glow.addColorStop(
          0,
          isLight
            ? index % 2
              ? "rgba(87,147,137,.18)"
              : "rgba(106,156,108,.20)"
            : index % 2
              ? "rgba(48,109,108,.24)"
              : "rgba(105,159,117,.22)",
        );

        glow.addColorStop(1, "rgba(0,0,0,0)");

        context.fillStyle = glow;
        context.fillRect(0, 0, width, height);
      }

      // Layered aurora with organic light filaments.
      context.save();
      context.lineCap = "round";

      const ribbon = context.createLinearGradient(
        0, height, width, 0,
      );

      ribbon.addColorStop(0, "rgba(70,140,120,0)");

      ribbon.addColorStop(
        0.24,
        isLight
          ? "rgba(74,142,115,.12)"
          : "rgba(118,218,178,.18)",
      );

      ribbon.addColorStop(
        0.55,
        isLight
          ? "rgba(62,140,124,.22)"
          : "rgba(170,230,199,.30)",
      );

      ribbon.addColorStop(
        0.80,
        isLight
          ? "rgba(40,126,125,.10)"
          : "rgba(62,185,169,.20)",
      );

      ribbon.addColorStop(1, "rgba(70,140,120,0)");

      context.strokeStyle = ribbon;

      const bands = width < 650 ? 12 : 24;
      const segments = width < 650 ? 32 : 64;

      for (let band = 0; band < bands; band++) {
        const layer = band / (bands - 1);

        context.globalAlpha = 0.28 + layer * 0.52;

        context.lineWidth = band < 4
          ? height * (0.045 + band * 0.014)
          : 0.55 + layer * 0.85;

        context.beginPath();

        for (let step = 0; step <= segments; step++) {
          const t = step / segments;
          const x = width * t;
          const envelope = Math.sin(t * Math.PI);

          const y = height * (
            0.78 - t * 0.53
            + 0.15 * Math.sin(t * 7 - time * 0.12)
            + 0.045 * Math.cos(t * 13 + time * 0.09)
            + (layer - 0.5) * 0.29 * envelope
          );

          if (step === 0) context.moveTo(x, y);
          else context.lineTo(x, y);
        }

        context.stroke();
      }

      context.restore();

      const phase = (time / 10) % 4;
      const scene = Math.floor(phase);

      let blend = Math.max(
        0, (phase - scene - 0.66) / 0.34,
      );

      blend = blend * blend * (3 - 2 * blend);

      pointerX += (targetX - pointerX) * 0.035;
      pointerY += (targetY - pointerY) * 0.035;

      const count = width < 650 ? 320 : 960;

      for (let index = 0; index < count; index++) {
        const particle = particles[Math.floor(index * particles.length / count)];

        const a = position(particle, scene, time);
        const b = position(
          particle, (scene + 1) % 4, time,
        );

        const x = width / 2 +
          a[0] * (1 - blend) + b[0] * blend +
          pointerX * particle.depth * 30;

        const y = height / 2 +
          a[1] * (1 - blend) + b[1] * blend +
          pointerY * particle.depth * 24;

        const alpha = 0.23 + particle.depth * 0.54 +
          Math.sin(particle.angle + time) * 0.08;

        context.fillStyle = isLight
          ? `rgba(55,99,74,${alpha})`
          : `rgba(192,224,207,${alpha})`;

        context.beginPath();
        context.arc(
          x, y, particle.size, 0, Math.PI * 2,
        );
        context.fill();
      }
    }

    function tick(timestamp: number) {
      frame = 0;

      if (
        document.hidden || !visible || paused || reduced.matches
      ) {
        previous = 0;
        return;
      }

      if (
        previous === 0 ||
        timestamp - previous >= 32
      ) {
        elapsed += previous
          ? Math.min(timestamp - previous, 80) / 1000
          : 0;

        previous = timestamp;
        motionTime.current = elapsed;
        const nextChapter = Math.floor(elapsed / 10) % 4;
        if (nextChapter !== currentChapter) {
          currentChapter = nextChapter;
          setChapter(nextChapter);
        }
        paint(elapsed);
      }

      frame = requestAnimationFrame(tick);
    }

    function sync() {
      cancelAnimationFrame(frame);
      frame = 0;
      previous = 0;

      if (document.hidden || !visible) return;

      paint(elapsed);

      if (!paused && !reduced.matches) {
        frame = requestAnimationFrame(tick);
      }
    }

    function resize() {
      if (!element || !context) return;

      width = Math.max(1, element.clientWidth);
      height = Math.max(1, element.clientHeight);

      const scale = Math.min(
        window.devicePixelRatio || 1, 1.5,
        Math.sqrt(2_400_000 / (width * height)),
      );

      element.width = Math.round(width * scale);
      element.height = Math.round(height * scale);

      context.setTransform(
        scale, 0, 0, scale, 0, 0,
      );

      paint(elapsed);
    }

    function move(event: PointerEvent) {
      if (paused || reduced.matches) return;

      targetX =
        event.clientX / Math.max(window.innerWidth, 1) - 0.5;

      targetY =
        event.clientY / Math.max(window.innerHeight, 1) - 0.5;
    }

    const observer = new ResizeObserver(resize);

    observer.observe(element);
    const intersection = new IntersectionObserver(entries => {
      visible = entries[0]?.isIntersecting ?? false;
      sync();
    });
    intersection.observe(element);

    document.addEventListener(
      "visibilitychange", sync,
    );

    window.addEventListener(
      "pointermove", move, { passive: true },
    );

    reduced.addEventListener("change", sync);
    light.addEventListener("change", sync);

    resize();
    sync();

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      intersection.disconnect();

      document.removeEventListener(
        "visibilitychange", sync,
      );

      window.removeEventListener(
        "pointermove", move,
      );

      reduced.removeEventListener("change", sync);
      light.removeEventListener("change", sync);
    };
  }, [paused]);

  return (
    <>
      <canvas
        ref={canvas}
        className="aegis-motion-canvas"
        aria-hidden="true"
      />
      <div className="aegis-motion-chapter" aria-hidden="true">
        <span>0{chapter + 1} / 04</span>
        <strong>{[
          "Discover opportunities",
          "Organize your work",
          "Build knowledge",
          "Keep intelligence private",
        ][chapter]}</strong>
      </div>
      <button
        type="button"
        className="aegis-motion-toggle"
        aria-pressed={paused}
        onClick={() => setPaused(value => !value)}
      >
        {paused ? <Play size={15}/> : <Pause size={15}/>}
        {paused ? "Resume motion" : "Pause motion"}
      </button>
    </>
  );
}
