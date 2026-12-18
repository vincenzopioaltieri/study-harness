import { useState, type MouseEvent } from "react";
import { computeRetrievability } from "../api";
import type { ConceptItem, CourseInfo, FsrsConfig } from "../types";

interface FsrsCurveProps {
  concept: ConceptItem;
  course: CourseInfo;
  config: FsrsConfig;
  compact?: boolean;
}

function dayDiffUtc(isoA: string, isoB: string): number {
  const a = new Date(isoA.slice(0, 10) + "T00:00:00Z").getTime();
  const b = new Date(isoB.slice(0, 10) + "T00:00:00Z").getTime();
  return Math.round((a - b) / 86_400_000);
}

export function FsrsCurve({ concept, course, config, compact = false }: FsrsCurveProps) {
  const [hoverInfo, setHoverInfo] = useState<{ x: number; y: number; day: number; r: number } | null>(
    null,
  );

  const fsrs = concept.fsrs;
  const S = Number(fsrs.stability || 0);
  const reps = Number(fsrs.reps || 0);

  if (S <= 0 || reps <= 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 dark:border-slate-700 p-4 text-center text-xs text-slate-500 dark:text-slate-400">
        Non ancora studiato — la curva della memoria apparirà dopo il primo ripasso.
      </div>
    );
  }

  const asOf = course.as_of || new Date().toISOString().slice(0, 10);
  const lastDay = fsrs.last_logical_day || asOf;
  const elapsedToday = Math.max(0, dayDiffUtc(asOf, lastDay));
  const dueOffset = fsrs.due_date ? dayDiffUtc(fsrs.due_date, asOf) : null;
  const uncappedOffset = fsrs.uncapped_due_date ? dayDiffUtc(fsrs.uncapped_due_date, asOf) : null;
  const examOffset = course.days_to_exam !== null ? Number(course.days_to_exam) : null;

  const maxHorizon = Math.max(
    14,
    dueOffset !== null ? dueOffset + 4 : 0,
    uncappedOffset !== null ? uncappedOffset + 4 : 0,
    examOffset !== null ? Math.min(examOffset + 4, 90) : 0,
  );

  const w20 = config.w20 || 0.1542;
  const rAt = (daysFromToday: number) =>
    computeRetrievability(elapsedToday + daysFromToday, S, w20);

  const W = 440;
  const H = compact ? 168 : 204;
  const padL = 38;
  const padR = 16;
  const padT = 14;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const xAt = (d: number) => padL + (Math.max(0, Math.min(maxHorizon, d)) / maxHorizon) * plotW;
  const yAt = (r: number) => padT + (1 - Math.max(0, Math.min(1, r))) * plotH;

  const samples = 60;
  const pts: string[] = [];
  for (let i = 0; i <= samples; i += 1) {
    const d = (i / samples) * maxHorizon;
    pts.push(`${i === 0 ? "M" : "L"} ${xAt(d).toFixed(1)} ${yAt(rAt(d)).toFixed(1)}`);
  }
  const lineD = pts.join(" ");
  const areaD = `${lineD} L ${xAt(maxHorizon).toFixed(1)} ${yAt(0).toFixed(1)} L ${xAt(0).toFixed(1)} ${yAt(0).toFixed(1)} Z`;

  const handleMove = (ev: MouseEvent<SVGRectElement>) => {
    const svg = ev.currentTarget.ownerSVGElement;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const relX = ((ev.clientX - rect.left) / rect.width) * W;
    const day = Math.max(0, Math.min(maxHorizon, ((relX - padL) / plotW) * maxHorizon));
    const r = rAt(day);
    setHoverInfo({ x: xAt(day), y: yAt(r), day, r });
  };

  const markers: Array<{ day: number | null; color: string; label: string }> = [
    { day: 0, color: "#64748b", label: "Oggi" },
    { day: dueOffset, color: "#10b981", label: "Scadenza" },
    {
      day: uncappedOffset !== null && uncappedOffset !== dueOffset ? uncappedOffset : null,
      color: "#94a3b8",
      label: "Non cap.",
    },
    {
      day: examOffset !== null && examOffset <= maxHorizon ? examOffset : null,
      color: "#ef4444",
      label: "Esame",
    },
  ];

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
        <span>
          Stabilità ~{Math.max(1, Math.round(S))}g · {reps} {reps === 1 ? "ripasso" : "ripassi"}
        </span>
        {hoverInfo ? (
          <span className="font-medium text-indigo-600 dark:text-indigo-400">
            Tra {Math.round(hoverInfo.day)}g · Ricordo {Math.round(hoverInfo.r * 100)}%
          </span>
        ) : (
          <span>Obiettivo {Math.round(config.desired_retention * 100)}%</span>
        )}
      </div>

      {concept.interval_capped_reason && (
        <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 px-2.5 py-1.5 text-xs text-amber-700 dark:text-amber-300">
          Ripasso anticipato automaticamente per arrivare pronto alla data d&apos;esame.
        </div>
      )}

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full h-auto rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 select-none"
      >
        {[1.0, 0.9, 0.75, 0.5].map((lvl) => {
          const y = yAt(lvl);
          return (
            <g key={lvl}>
              <line
                x1={padL}
                y1={y}
                x2={W - padR}
                y2={y}
                className="stroke-slate-200 dark:stroke-slate-800"
                strokeWidth={1}
              />
              <text
                x={padL - 6}
                y={y + 4}
                textAnchor="end"
                className="fill-slate-400 dark:fill-slate-500 text-[11px]"
              >
                {Math.round(lvl * 100)}%
              </text>
            </g>
          );
        })}

        <line
          x1={padL}
          y1={yAt(config.desired_retention || 0.9)}
          x2={W - padR}
          y2={yAt(config.desired_retention || 0.9)}
          stroke="#0ea5e9"
          strokeWidth={1.2}
          strokeDasharray="4 4"
        />

        {examOffset !== null && (
          <line
            x1={padL}
            y1={yAt(config.exam_retrievability_floor || 0.92)}
            x2={W - padR}
            y2={yAt(config.exam_retrievability_floor || 0.92)}
            stroke="#f59e0b"
            strokeWidth={1.2}
            strokeDasharray="3 3"
          />
        )}

        <path d={areaD} fill="#6366f1" fillOpacity={0.12} />
        <path d={lineD} fill="none" stroke="#6366f1" strokeWidth={2.3} />

        {markers.map((m) => {
          if (m.day === null || m.day < 0 || m.day > maxHorizon) return null;
          const x = xAt(m.day);
          const y = yAt(rAt(m.day));
          const labelX = Math.min(W - padR - 22, Math.max(padL + 18, x));
          return (
            <g key={m.label}>
              <line
                x1={x}
                y1={padT}
                x2={x}
                y2={H - padB}
                stroke={m.color}
                strokeWidth={1.2}
                strokeDasharray="4 3"
              />
              <circle cx={x} cy={y} r={3.8} fill={m.color} />
              <text
                x={labelX}
                y={H - 7}
                textAnchor="middle"
                fill={m.color}
                className="text-[11px] font-semibold"
              >
                {m.label}
              </text>
            </g>
          );
        })}

        {hoverInfo && (
          <g>
            <line
              x1={hoverInfo.x}
              y1={padT}
              x2={hoverInfo.x}
              y2={H - padB}
              stroke="#6366f1"
              strokeOpacity={0.45}
              strokeWidth={1}
            />
            <circle cx={hoverInfo.x} cy={hoverInfo.y} r={4.5} fill="#6366f1" />
          </g>
        )}

        <rect
          x={padL}
          y={padT}
          width={plotW}
          height={plotH}
          fill="transparent"
          onMouseMove={handleMove}
          onMouseLeave={() => setHoverInfo(null)}
        />
      </svg>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
        {fsrs.due_date && <span>Prossimo ripasso: {fsrs.due_date.slice(0, 10)}</span>}
        {concept.projected_exam_retrievability !== null && (
          <span>
            Ricordo stimato all&apos;esame: {Math.round(concept.projected_exam_retrievability * 100)}%
          </span>
        )}
      </div>
    </div>
  );
}
