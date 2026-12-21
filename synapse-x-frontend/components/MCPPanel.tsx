import React, { useState, useEffect } from 'react';
import { Globe, Wrench, RefreshCw } from 'lucide-react';
import { fetchMCPServers, MCPServerInfo } from '../services/api';

/** Lists the MCP servers shipped by the backend package and the tools each exposes. */
const MCPPanel: React.FC = () => {
  const [servers, setServers] = useState<MCPServerInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    fetchMCPServers()
      .then((data) => {
        setServers(data);
        setError(false);
      })
      .catch(() => setError(true))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="glass animated-border rounded-2xl p-5 bg-black/95 group">
      <div className="star-layer"></div>
      <div className="flex items-center justify-between mb-4 relative z-10">
        <h3 className="text-xs font-orbitron text-[#A855F7] uppercase tracking-widest flex items-center gap-2">
          <Globe className="w-3.5 h-3.5" /> MCP SERVERS
        </h3>
        <div className="flex items-center gap-2">
          {error && <span className="text-[8px] text-red-400 font-mono">API UNREACHABLE</span>}
          <span className="text-[8px] text-slate-600 font-mono">stdio</span>
        </div>
      </div>

      <div className="space-y-2 relative z-10">
        {loading ? (
          <div className="flex items-center justify-center py-4 text-slate-600 text-[10px] font-mono">
            <RefreshCw className="w-3 h-3 mr-2 animate-spin" /> Loading server list…
          </div>
        ) : servers.length > 0 ? (
          servers.map((server) => (
            <div key={server.name} className="p-2 rounded-lg border border-white/5 bg-white/5 group-hover:border-[#A855F7]/30 transition-all">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-space font-bold text-slate-300">{server.name}</span>
                <span className="text-[8px] font-mono text-slate-600">{server.tools.length} tools</span>
              </div>
              <div className="flex flex-wrap gap-1 mt-1.5">
                {server.tools.map((tool) => (
                  <span
                    key={tool.name}
                    title={tool.description}
                    className="flex items-center gap-1 text-[8px] font-mono text-[#A855F7] border border-[#A855F7]/20 rounded px-1 py-0.5"
                  >
                    <Wrench className="w-2 h-2" /> {tool.name}
                  </span>
                ))}
              </div>
            </div>
          ))
        ) : (
          <div className="text-[10px] text-slate-600 font-mono text-center py-2">No MCP servers listed</div>
        )}
      </div>
    </div>
  );
};

export default MCPPanel;
