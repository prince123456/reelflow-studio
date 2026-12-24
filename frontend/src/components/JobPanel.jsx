import { AlertTriangle, Check, Circle, Download, ExternalLink, Loader2, Send, X } from 'lucide-react'

const STEPS = [
  ['script', 'Generating Script'],
  ['visuals', 'Creating Visuals'],
  ['audio', 'Synthesizing Audio'],
  ['rendering', 'Rendering & Watermarking'],
  ['uploading', 'Uploading to Socials'],
  ['done', 'Done'],
]

export const isRunning = (job) => job && !['done', 'failed'].includes(job.status)

function stepState(job, index) {
  const current = STEPS.findIndex(([key]) => key === job.status)
  const uploaded = Object.keys(job.results).length > 0
  if (job.status === 'done') return index === 4 && !uploaded ? 'skipped' : 'complete'
  if (job.status === 'failed') {
    const reached = job.duration ? 4 : job.progress >= 60 ? 3 : job.progress >= 40 ? 2 : job.progress >= 10 ? 1 : 0
    return index < reached ? 'complete' : index === reached ? 'failed' : 'pending'
  }
  return index < current ? 'complete' : index === current ? 'active' : 'pending'
}

const ICONS = {
  complete: <Check className="size-4 text-emerald-400" />,
  active: <Loader2 className="size-4 animate-spin text-violet-400" />,
  failed: <X className="size-4 text-red-400" />,
  pending: <Circle className="size-4 text-zinc-700" />,
  skipped: <Circle className="size-4 text-zinc-700" />,
}

export default function JobPanel({ job, platforms, onPublish }) {
  const vertical = job.request.format === '9:16'
  const unpublished = platforms.filter((p) => job.results[p]?.status !== 'published')

  return (
    <div className="card space-y-4">
      <div>
        <h2 className="font-semibold">{job.script?.title || job.request.topic.slice(0, 80)}</h2>
        <p className="text-xs text-zinc-500">
          {job.request.format}{job.duration ? ` · ${Math.round(job.duration)}s` : ''}
        </p>
      </div>

      <ol className="space-y-1.5">
        {STEPS.map(([key, label], i) => {
          const state = stepState(job, i)
          return (
            <li key={key} className={`flex items-center gap-2 text-sm ${state === 'pending' || state === 'skipped' ? 'text-zinc-600' : ''}`}>
              {ICONS[state]} {label}
              {state === 'skipped' && <span className="text-xs">(preview only)</span>}
              {state === 'active' && <span className="text-xs text-zinc-500">{job.message}</span>}
            </li>
          )
        })}
      </ol>
      <div className="h-1.5 overflow-hidden rounded-full bg-zinc-800">
        <div className="h-full bg-violet-500 transition-all" style={{ width: `${job.progress}%` }} />
      </div>

      {job.error && <p className="rounded-lg bg-red-950/60 p-3 text-sm break-words text-red-300">{job.error}</p>}
      {job.warnings.map((w) => (
        <p key={w} className="flex gap-2 text-sm text-amber-300"><AlertTriangle className="size-4 shrink-0" />{w}</p>
      ))}

      {job.video_expired && !isRunning(job) && (
        <p className="flex gap-2 text-sm text-amber-300"><AlertTriangle className="size-4 shrink-0" />The server no longer has this video. Generate it again.</p>
      )}
      {job.video_url && (
        <>
          <video
            key={job.video_url}
            src={job.video_url}
            controls
            playsInline
            className={`mx-auto w-full rounded-xl bg-black ${vertical ? 'aspect-[9/16] max-w-xs' : 'aspect-video'}`}
          />
          <div className="flex flex-wrap gap-2">
            <a className="btn-ghost" href={job.video_url} download={`reelflow-${job.id.slice(0, 8)}.mp4`}>
              <Download className="size-4" /> Download MP4
            </a>
            <button className="btn-primary" disabled={isRunning(job) || !unpublished.length} onClick={() => onPublish(unpublished)}>
              <Send className="size-4" /> Publish to selected
            </button>
          </div>
        </>
      )}

      {Object.entries(job.results).map(([platform, r]) => (
        <div key={platform} className="rounded-lg border border-zinc-800 p-3 text-sm">
          <div className="flex items-center gap-2 capitalize">
            {r.status === 'published' ? ICONS.complete : r.status === 'failed' ? ICONS.failed : ICONS.skipped}
            {platform} · {r.status}
            {r.url && (
              <a href={r.url} target="_blank" rel="noreferrer" className="ml-auto flex items-center gap-1 text-violet-300 normal-case hover:underline">
                View post <ExternalLink className="size-3" />
              </a>
            )}
          </div>
          {r.detail && <p className="mt-1 text-xs break-words text-zinc-400">{r.detail}</p>}
        </div>
      ))}
    </div>
  )
}
