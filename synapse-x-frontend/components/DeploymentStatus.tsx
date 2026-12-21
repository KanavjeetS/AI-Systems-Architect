import React from 'react';
import { FileCode, Container, GitBranch, Terminal, FileCheck } from 'lucide-react';
import { SystemStatus, DevOpsData } from '../types';

interface DeploymentStatusProps {
  status: SystemStatus;
  devopsData?: DevOpsData | null;
}

/**
 * Deployment artifacts produced by the last build. Nothing is deployed: the backend returns
 * the Dockerfile, deploy script and CI workflow as files for you to use.
 */
const DeploymentStatus: React.FC<DeploymentStatusProps> = ({ status, devopsData }) => {
  const isComplete = status === SystemStatus.COMPLETE;
  const isDeploying = status === SystemStatus.DEPLOYING;
  const meta = devopsData?.infra_metadata;

  const artifacts = [
    { name: 'DOCKERFILE', icon: <Container className="w-4 h-4" />, present: Boolean(devopsData?.dockerfile) },
    { name: 'DEPLOY.SH', icon: <Terminal className="w-4 h-4" />, present: Boolean(devopsData?.deployment_script) },
    { name: 'CI WORKFLOW', icon: <GitBranch className="w-4 h-4" />, present: Boolean(devopsData?.ci_config) },
    { name: meta ? `PORT ${meta.exposed_port}` : 'PORT', icon: <FileCode className="w-4 h-4" />, present: Boolean(meta) },
  ];

  const label = (present: boolean) => (present ? 'GENERATED' : isDeploying ? 'PENDING' : isComplete ? 'NOT NEEDED' : '—');

  return (
    <div className="glass animated-border rounded-2xl h-[300px] p-6 relative flex flex-col gap-4 bg-black/95">
      <div className="star-layer"></div>
      <div className="flex items-center justify-between z-10 relative">
        <h3 className="text-xs font-orbitron text-[#00FF52] uppercase tracking-widest mb-1">DEPLOYMENT ARTIFACTS</h3>
        <div className="flex items-center gap-1.5 px-2 py-0.5 bg-[#00FF52]/10 border border-[#00FF52]/30 rounded text-[8px] text-[#00FF52] font-orbitron">
          <FileCheck className="w-3 h-3" /> {devopsData ? `${devopsData.status.files_generated} FILES` : 'NONE YET'}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 relative z-10">
        {artifacts.map((item) => (
          <div
            key={item.name}
            className={`p-3 rounded-xl flex flex-col gap-2 border transition-all duration-500 ${
              item.present ? 'bg-[#00FF52]/5 border-[#00FF52]/30' : isDeploying ? 'bg-amber-500/5 border-amber-500/30' : 'bg-black border-white/5'
            }`}
          >
            <div className={`p-1.5 w-fit rounded-lg border ${item.present ? 'bg-[#00FF52]/20 border-[#00FF52]/40 text-[#00FF52]' : 'bg-black border-white/10 text-slate-500'}`}>
              {item.icon}
            </div>
            <div>
              <div className="text-[9px] font-orbitron text-slate-400 uppercase tracking-tighter">{item.name}</div>
              <div className={`text-[10px] font-mono font-bold ${item.present ? 'text-[#00FF52]' : 'text-slate-600'}`}>{label(item.present)}</div>
            </div>
          </div>
        ))}
      </div>

      <div className="mt-auto pt-3 border-t border-white/10 relative z-10 text-[9px] font-mono text-slate-500">
        {meta
          ? `${meta.container_runtime} · ${meta.ci_provider} · health check on /health. Files are returned, not deployed.`
          : 'Deployment files appear here when the plan includes deployment work.'}
      </div>
    </div>
  );
};

export default DeploymentStatus;
