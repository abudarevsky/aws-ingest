import * as React from "react";
import { Card, CardHeader, CardTitle, CardDescription, CardContent } from "@/components/ui/card";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Separator } from "@/components/ui/separator";
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, Legend, ResponsiveContainer
} from "recharts";

type Row = { date: string; type: string; state: string; count: number };
type Props = {
  data: Row[];                    // from GET /metrics?from=...&to=...
  title?: string;
  description?: string;
};

type SeriesKeyMode = "type" | "state";

/**
 * Transforms [{date,type,state,count}] -> [{date, "<seriesKey value A>": n, "<seriesKey value B>": m, ...}]
 * Example: with seriesKey="state", you get keys like "erased", "erasure failed" stacked per date.
 */
function pivotForStacked(data: Row[], seriesKey: SeriesKeyMode) {
  // stable sort by date
  const rows = [...data].sort((a, b) => a.date.localeCompare(b.date));
  const byDate: Record<string, Record<string, number>> = {};
  const allSeries = new Set<string>();

  for (const r of rows) {
    const k = r[seriesKey];             // "type" or "state"
    allSeries.add(k);
    byDate[r.date] ||= {};
    byDate[r.date][k] = (byDate[r.date][k] || 0) + r.count;
  }

  const dates = Object.keys(byDate).sort();
  const chartRows = dates.map(d => ({ date: d, ...byDate[d] }));

  return { chartRows, series: Array.from(allSeries).sort() };
}

export function MetricsChartCard({ data, title = "Processed devices", description = "Counts by date" }: Props) {
  const [mode, setMode] = React.useState<SeriesKeyMode>("state"); // stack by "state" or "type"
  const { chartRows, series } = React.useMemo(() => pivotForStacked(data, mode), [data, mode]);

  return (
    <Card className="w-full">
      <CardHeader className="flex flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle className="text-xl">{title}</CardTitle>
          <CardDescription>{description} • stacked by <span className="font-medium">{mode}</span></CardDescription>
        </div>
        <ToggleGroup type="single" value={mode} onValueChange={(v) => v && setMode(v as SeriesKeyMode)} className="justify-end">
          <ToggleGroupItem value="state" aria-label="Stack by state">State</ToggleGroupItem>
          <ToggleGroupItem value="type" aria-label="Stack by type">Type</ToggleGroupItem>
        </ToggleGroup>
      </CardHeader>
      <Separator />
      <CardContent className="pt-6">
        <div className="h-80 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartRows} stackOffset="expand">
              <XAxis dataKey="date" tick={{ fontSize: 12 }} />
              <YAxis allowDecimals={false} />
              <Tooltip
                formatter={(v: any, n: string) => [v as number, n]}
                labelFormatter={(label) => `Date: ${label}`}
              />
              <Legend />
              {series.map((key) => (
                <Bar key={key} dataKey={key} stackId="a" />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}
