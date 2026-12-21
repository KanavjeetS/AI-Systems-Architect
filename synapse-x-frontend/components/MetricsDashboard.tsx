import React from 'react';
import { XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, BarChart, Bar } from 'recharts';

interface MetricsDashboardProps {
  duration?: number;
  files?: Record<string, string>;
  issuesFound?: number;
  issuesFixed?: number;
}

/** Real numbers from the last /build response: run time, generated files and audit results. */
const MetricsDashboard: React.FC<MetricsDashboardProps> = ({ duration = 0, files = {}, issuesFound = 0, issuesFixed = 0 }) => {
  const entries: [string, string][] = Object.entries(files);
  const data = entries.map(([path, content]) => ({
    file: path.split('/').pop() || path,
    path,
    lines: content ? content.split('\n').length : 0,
  }));
  const hasRun = data.length > 0;

  return (
    <div className="glass animated-border rounded-2xl p-6 relative flex flex-col gap-4 flex-grow bg-black/95">
      <div className="star-layer"></div>
      <div className="flex items-center justify-between relative z-10">
        <h3 className="text-xs font-orbitron text-slate-300 uppercase tracking-widest">LAST BUILD</h3>
        <div className="flex items-center gap-1.5">
          <div className="w-2 h-2 rounded-full bg-[#00AEFF]"></div>
          <span className="text-[10px] text-slate-500 font-space uppercase tracking-widest">LINES PER FILE</span>
        </div>
      </div>

      <div className="relative flex-grow min-h-[140px] w-full min-w-0 z-10">
        {hasRun ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
              <XAxis dataKey="file" stroke="#64748b" fontSize={8} tickLine={false} axisLine={false} interval={0} />
              <YAxis stroke="#64748b" fontSize={9} tickLine={false} axisLine={false} allowDecimals={false} />
              <Tooltip
                contentStyle={{ backgroundColor: '#000', border: '1px solid #ffffff20', fontSize: 10 }}
                labelFormatter={(_, payload) => payload?.[0]?.payload?.path ?? ''}
              />
              <Bar dataKey="lines" fill="#00AEFF" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <div className="h-full flex items-center justify-center text-[10px] text-slate-600 font-mono">
            Run a build to see the generated files
          </div>
        )}
      </div>

      <div className="grid grid-cols-3 gap-2 mt-auto relative z-10">
        <div className="bg-black/60 border border-white/5 rounded-lg p-2">
          <div className="text-[8px] text-slate-500 font-orbitron uppercase">Pipeline</div>
          <div className="text-xs font-mono text-[#00FF52]">{hasRun ? `${(duration * 1000).toFixed(0)} ms` : '—'}</div>
        </div>
        <div className="bg-black/60 border border-white/5 rounded-lg p-2">
          <div className="text-[8px] text-slate-500 font-orbitron uppercase">Files</div>
          <div className="text-xs font-mono text-[#00AEFF]">{hasRun ? data.length : '—'}</div>
        </div>
        <div className="bg-black/60 border border-white/5 rounded-lg p-2">
          <div className="text-[8px] text-slate-500 font-orbitron uppercase">Issues fixed</div>
          <div className="text-xs font-mono text-[#A855F7]">{hasRun ? `${issuesFixed} / ${issuesFound}` : '—'}</div>
        </div>
      </div>
    </div>
  );
};

export default MetricsDashboard;
