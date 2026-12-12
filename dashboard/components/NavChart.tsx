"use client";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { DailyNavPoint, BenchmarkPoint, formatINR } from "@/lib/api";

interface Props {
  navPoints: DailyNavPoint[];
  niftyPoints: BenchmarkPoint[];
  initialCapital: number;
}

interface ChartPoint {
  date: string;
  portfolio: number;
  nifty: number;
}

function shortDate(isoDate: string): string {
  const d = new Date(isoDate);
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
}

export function NavChart({ navPoints, niftyPoints, initialCapital }: Props) {
  const niftyMap = new Map(niftyPoints.map((p) => [p.date, p.nav]));

  const data: ChartPoint[] = navPoints.map((p) => ({
    date: shortDate(p.date),
    portfolio: p.nav,
    nifty: niftyMap.get(p.date) ?? initialCapital,
  }));

  if (data.length === 0) {
    return (
      <div className="flex h-64 items-center justify-center rounded-xl bg-[#f7f7f7] text-sm text-[#616161]">
        No NAV data yet — first run will populate this chart.
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={data} margin={{ top: 4, right: 4, bottom: 4, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#ebebeb" vertical={false} />
        <XAxis
          dataKey="date"
          tick={{ fill: "#616161", fontSize: 11, fontFamily: "Inter, sans-serif" }}
          axisLine={false}
          tickLine={false}
          dy={6}
        />
        <YAxis
          tickFormatter={(v) => formatINR(v)}
          tick={{ fill: "#616161", fontSize: 11, fontFamily: "Inter, sans-serif" }}
          axisLine={false}
          tickLine={false}
          width={80}
        />
        <Tooltip
          contentStyle={{
            backgroundColor: "#ffffff",
            border: "1px solid rgba(0,0,0,0.1)",
            borderRadius: "10px",
            boxShadow: "0 8px 20px -4px rgba(0,0,0,0.12)",
            color: "#101010",
            fontSize: 12,
            fontFamily: "Inter, sans-serif",
          }}
          formatter={(value: number, name: string) => [
            formatINR(value, 0),
            name === "portfolio" ? "Portfolio" : "Nifty 50 TRI",
          ]}
          labelStyle={{ color: "#616161", marginBottom: 4 }}
        />
        <Line
          type="monotone"
          dataKey="portfolio"
          stroke="#136835"
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, fill: "#136835", stroke: "#136835" }}
        />
        <Line
          type="monotone"
          dataKey="nifty"
          stroke="#8a8a8a"
          strokeWidth={1.5}
          strokeDasharray="4 4"
          dot={false}
          activeDot={{ r: 3, fill: "#616161", stroke: "#616161" }}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
