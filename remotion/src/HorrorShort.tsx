import React from "react";
import {
  AbsoluteFill,
  Audio,
  Img,
  OffthreadVideo,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export interface SceneItem {
  img: string;
  video?: string;
  vfxMode?: string;
  caption: string;
  start: number;
  end: number;
}

export interface CaptionChunk {
  text: string;
  start: number;
  end: number;
  isTwist?: boolean;
}

export interface HorrorProps {
  durationSec: number;
  twistStartSec: number;
  audioUrl: string;
  hookText: string;
  twistLine: string;
  brandTag: string;
  scenes: SceneItem[];
  captions?: CaptionChunk[];
}

const PARTICLES = Array.from({ length: 26 }, (_, i) => ({
  id: i,
  x: (i * 37 + 13) % 100,
  size: 2 + (i % 4),
  speed: 1.4 + (i % 5) * 0.45,
  phase: (i * 19) % 100,
  opacity: 0.22 + (i % 4) * 0.12,
}));

export const HorrorShort: React.FC<HorrorProps> = ({
  durationSec,
  twistStartSec,
  audioUrl,
  hookText,
  twistLine,
  brandTag,
  scenes,
  captions = [],
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const punchFrame = Math.round(fps * 3.0);
  const punchBump = interpolate(frame, [punchFrame - 5, punchFrame, punchFrame + 12], [0, 0.045, 0.0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const t = frame / fps;
  const isTwist = t >= twistStartSec;

  // Zero-flash scene resolver
  let activeIdx = 0;
  for (let i = 0; i < scenes.length; i++) {
    if (t >= scenes[i].start) {
      activeIdx = i;
    }
  }
  const active = scenes[activeIdx] || { img: "art/scene_1.jpg", caption: hookText, start: 0, end: durationSec };

  const localDur = Math.max(1, active.end - active.start);
  const elapsed = Math.max(0, t - active.start);
  const progress = Math.min(1, elapsed / localDur);

  // 2.5D Cinematic Horror Motion: parallax pan + subtle handheld eerie sway + zoom
  const baseScale =
    activeIdx % 2 === 0
      ? interpolate(progress, [0, 1], [1.06, 1.18])
      : interpolate(progress, [0, 1], [1.18, 1.06]);
  const panX =
    activeIdx % 2 === 0
      ? interpolate(progress, [0, 1], [-18, 18])
      : interpolate(progress, [0, 1], [18, -18]);
  const handheldX = Math.sin(frame * 0.17) * (isTwist ? 7.5 : 3.2);
  const handheldY = Math.cos(frame * 0.13) * (isTwist ? 6.0 : 2.5);
  const handheldRot = Math.sin(frame * 0.11) * (isTwist ? 0.9 : 0.35);

  const cutDip = activeIdx > 0 && elapsed < 0.25 ? interpolate(elapsed, [0, 0.25], [0.18, 1.0]) : 1.0;
  const flicker = (isTwist ? 0.87 + 0.13 * Math.sin(frame * 1.5) : 0.96 + 0.04 * Math.sin(frame * 0.25)) * cutDip;

  // Subtle lightning flash right on the twist reveal
  const twistDelta = Math.abs(t - twistStartSec);
  const lightningOpacity = twistDelta < 0.18 ? interpolate(twistDelta, [0, 0.18], [0.55, 0.0]) : 0.0;

  // Drifting animated horror fog coordinates
  const fogShift1 = ((frame * 1.1) % 600) - 300;
  const fogShift2 = -((frame * 0.8) % 600) + 300;

  // Live word-chunk caption lookup
  let currentCaption = isTwist ? twistLine : hookText;
  let captionElapsed = 0.2;
  if (captions.length > 0) {
    let cIdx = 0;
    for (let i = 0; i < captions.length; i++) {
      if (t >= captions[i].start) cIdx = i;
    }
    const c = captions[cIdx];
    if (c) {
      currentCaption = c.text;
      captionElapsed = Math.max(0, t - c.start);
    }
  }
  const popScale = interpolate(Math.min(0.14, captionElapsed), [0, 0.14], [0.94, 1.0]);

  return (
    <AbsoluteFill style={{ backgroundColor: "#040204", fontFamily: "DejaVu Sans, sans-serif", overflow: "hidden" }}>
      <Audio src={staticFile(audioUrl)} />

      {/* Layer 1: Real AI Video (Hero Scenes) OR 2.5D Parallax Horror Image */}
      <AbsoluteFill style={{ opacity: flicker }}>
        {active.video ? (
          scenes.map((sc, idx) => {
            if (!sc.video) return null;
            const fromF = Math.max(0, Math.round(sc.start * fps));
            const durF = Math.max(1, Math.round((sc.end - sc.start) * fps));
            return (
              <Sequence key={`ai-vid-${idx}`} from={fromF} durationInFrames={durF}>
                <OffthreadVideo
                  src={staticFile(sc.video)}
                  muted
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    transform: `scale(${1.02 + punchBump})`,
                    filter: isTwist
                      ? "contrast(1.22) saturate(0.75) brightness(0.80)"
                      : "contrast(1.10) saturate(0.88) brightness(0.88)",
                  }}
                />
              </Sequence>
            );
          })
        ) : (
          <Img
            src={staticFile(active.img)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: `translate(${panX + handheldX}px, ${handheldY}px) scale(${baseScale + punchBump}) rotate(${handheldRot}deg)`,
              filter: isTwist
                ? "contrast(1.26) saturate(0.70) brightness(0.76)"
                : "contrast(1.14) saturate(0.84) brightness(0.84)",
            }}
          />
        )}
      </AbsoluteFill>

      {/* Layer 2: Live Animated Drifting Horror Fog (₹0 Unlimited VFX) */}
      <AbsoluteFill style={{ pointerEvents: "none", mixBlendMode: "screen", opacity: isTwist ? 0.34 : 0.22 }}>
        <div
          style={{
            position: "absolute",
            bottom: -120,
            left: fogShift1 - 200,
            width: 1700,
            height: 760,
            background:
              "radial-gradient(ellipse at center, rgba(180,190,210,0.28) 0%, rgba(120,15,25,0.12) 45%, rgba(0,0,0,0) 75%)",
            filter: "blur(42px)",
          }}
        />
        <div
          style={{
            position: "absolute",
            top: 220,
            left: fogShift2 - 200,
            width: 1600,
            height: 620,
            background:
              "radial-gradient(ellipse at center, rgba(160,170,190,0.20) 0%, rgba(0,0,0,0) 70%)",
            filter: "blur(50px)",
          }}
        />
      </AbsoluteFill>

      {/* Layer 3: Drifting Eerie Dust / Ash Particles */}
      <AbsoluteFill style={{ pointerEvents: "none" }}>
        {PARTICLES.map((p) => {
          const yPos = ((p.phase * 19.2 + frame * p.speed * 2.4) % 1980) - 30;
          const xDrift = Math.sin(frame * 0.04 + p.id) * 18;
          return (
            <div
              key={p.id}
              style={{
                position: "absolute",
                left: `${p.x}%`,
                top: yPos,
                width: p.size,
                height: p.size,
                borderRadius: "50%",
                transform: `translateX(${xDrift}px)`,
                backgroundColor: isTwist ? "rgba(255, 110, 110, 0.75)" : "rgba(230, 235, 245, 0.65)",
                opacity: p.opacity,
              }}
            />
          );
        })}
      </AbsoluteFill>

      {/* Layer 4: Moody Crimson-Black Vignette & Twist Lightning Flash */}
      <AbsoluteFill
        style={{
          background: isTwist
            ? "radial-gradient(circle, rgba(28,0,5,0.16) 24%, rgba(0,0,0,0.92) 100%)"
            : "radial-gradient(circle, rgba(0,0,0,0.10) 35%, rgba(0,0,0,0.86) 100%)",
        }}
      />
      {lightningOpacity > 0 && (
        <AbsoluteFill style={{ backgroundColor: `rgba(255, 240, 240, ${lightningOpacity})`, pointerEvents: "none" }} />
      )}

      {/* Top Subtle Brand Badge */}
      <div
        style={{
          position: "absolute",
          top: 96,
          width: "100%",
          textAlign: "center",
          letterSpacing: 6,
          fontSize: 26,
          fontWeight: 700,
          color: "rgba(225, 45, 55, 0.88)",
          textTransform: "uppercase",
          textShadow: "0 2px 14px rgba(0,0,0,0.95)",
        }}
      >
        {brandTag}
      </div>

      {/* Live Spoken Word-Synced Horror Captions */}
      <div
        style={{
          position: "absolute",
          bottom: 340,
          left: 56,
          right: 56,
          textAlign: "center",
          transform: `scale(${popScale})`,
          padding: "22px 28px",
          borderRadius: 18,
          backgroundColor: isTwist ? "rgba(105, 8, 16, 0.78)" : "rgba(6, 5, 9, 0.72)",
          border: isTwist ? "2px solid rgba(255, 72, 82, 0.75)" : "1px solid rgba(255,255,255,0.16)",
          boxShadow: "0 14px 40px rgba(0,0,0,0.80)",
        }}
      >
        <div
          style={{
            color: isTwist ? "#FFE8EA" : "#FFFFFF",
            fontSize: isTwist ? 54 : 52,
            fontWeight: 900,
            lineHeight: 1.22,
            textShadow: "0 4px 18px rgba(0,0,0,0.95)",
          }}
        >
          {currentCaption}
        </div>
      </div>

      {/* Bottom Progress Bar */}
      <div
        style={{
          position: "absolute",
          bottom: 0,
          left: 0,
          height: 8,
          width: `${Math.min(100, (t / Math.max(1, durationSec)) * 100)}%`,
          backgroundColor: "#D11D27",
        }}
      />
    </AbsoluteFill>
  );
};
