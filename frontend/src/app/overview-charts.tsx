"use client";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { OverviewMetrics } from "@/types/plant";

export function TimelineChart({
  data,
  reduceMotion,
}: {
  data: OverviewMetrics["timeline"];
  reduceMotion: boolean | null;
}) {
  return (
    <ResponsiveContainer width="100%" height="100%" minWidth={0}>
      <AreaChart data={data}>
        <defs>
          <linearGradient id="gradHigh" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor="#F05D70" stopOpacity={0.45} />
            <stop offset="95%" stopColor="#F05D70" stopOpacity={0} />
          </linearGradient>
          <linearGradient id="gradLow" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor="#18D7CB" stopOpacity={0.4} />
            <stop offset="95%" stopColor="#18D7CB" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(150,190,210,0.08)" />
        <XAxis
          dataKey="time"
          tickFormatter={(v) =>
            new Date(v).toLocaleString(undefined, {
              day: "numeric",
              month: "short",
              hour: "2-digit",
            })
          }
          stroke="#91A5B8"
          fontSize={11}
        />
        <YAxis stroke="#91A5B8" fontSize={11} />
        <Tooltip
          contentStyle={{
            backgroundColor: "#0D1B28",
            borderColor: "rgba(150,190,210,0.2)",
            borderRadius: 10,
            fontSize: 12,
          }}
        />
        <Area
          isAnimationActive={!reduceMotion}
          animationDuration={350}
          type="monotone"
          dataKey="total"
          stroke="#18D7CB"
          fill="url(#gradLow)"
          strokeWidth={2}
        />
        <Area
          isAnimationActive={!reduceMotion}
          animationDuration={350}
          type="monotone"
          dataKey="high"
          stroke="#F05D70"
          fill="url(#gradHigh)"
          strokeWidth={2}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function PriorityChart({
  pieData,
  reduceMotion,
}: {
  pieData: { name: string; value: number; color: string }[];
  reduceMotion: boolean | null;
}) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <PieChart>
        <Pie
          isAnimationActive={!reduceMotion}
          animationDuration={350}
          data={pieData}
          dataKey="value"
          nameKey="name"
          innerRadius={48}
          outerRadius={70}
          paddingAngle={3}
        >
          {pieData.map((entry) => (
            <Cell key={entry.name} fill={entry.color} />
          ))}
        </Pie>
        <Tooltip
          contentStyle={{
            backgroundColor: "#0D1B28",
            borderColor: "rgba(150,190,210,0.2)",
            borderRadius: 10,
            fontSize: 12,
          }}
        />
      </PieChart>
    </ResponsiveContainer>
  );
}
