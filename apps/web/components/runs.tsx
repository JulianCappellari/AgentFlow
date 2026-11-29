'use client';

import { useEffect, useState } from 'react';
import { Activity, ArrowLeft, ArrowRight, Check, CircleHelp, Clock3, FileJson, History, RefreshCw, ShieldCheck, Sparkles, Square, Trash2, X } from 'lucide-react';
import { api, errorText, isActive, storyDate, type Approval, type RunDetail, type RunEvent, type RunProgress, type RunSummary } from '../lib/api';
import { DetailsJson, Empty, ErrorBox, Loading, Modal, Status } from './ui';

const eventLabels: Record<string, string> = {
  'run.queued': 'Ejecución en cola', 'run.started': 'Ejecución iniciada', 'run.succeeded': 'Ejecución completada',
  'run.cancel_requested': 'Cancelación solicitada', 'run.cancelled': 'Ejecución cancelada',
  'run.failed': 'Ejecución fallida', 'run.unknown': 'Reconciliación pendiente',
  'node.started': 'Nodo iniciado', 'node.succeeded': 'Nodo completado', 'node.failed': 'Nodo fallido',
  'node.skipped': 'Rama omitida', 'node.cancelled': 'Nodo cancelado', 'node.interrupted': 'Nodo interrumpido',
  'node.retry_scheduled': 'Reintento en cola', 'node.unknown': 'Resultado sin confirmar',
  'approval.requested': 'Aprobación solicitada', 'approval.approved': 'Aprobación confirmada',
  'approval.rejected': 'Aprobación rechazada', 'approval.expired': 'Aprobación vencida',
  'effect.intent_recorded': 'Intención de envío registrada', 'effect.reconciled': 'Envío reconciliado',
};

export function RunTable({ rows, onOpen, compact = false }: { rows: RunSummary[]; onOpen: (id: string) => void; compact?: boolean }) {
  if (!rows.length) return compact
    ? <p className="compact-empty"><Activity size={17} /> Las ejecuciones de este flujo van a aparecer acá.</p>
    : <Empty icon={<History size={24} />} title="Aún no hay ejecuciones" detail="Publicá un flujo y ejecutalo para consultar su historial." />;
  return <div className="run-table-wrap"><table className="run-table">
    <thead><tr><th>Flujo</th><th>Estado</th><th>Fecha</th><th>Versión</th><th><span className="sr-only">Abrir</span></th></tr></thead>
    <tbody>{rows.map((run) => <tr key={run.id}>
      <td><button type="button" className="row-link" onClick={() => onOpen(run.id)}>{run.name}<small>{run.id.slice(0, 8)}</small></button></td>
      <td><Status status={run.status} /></td><td>{storyDate(run.created_at)}</td><td><span className="mono">v{run.version}</span></td>
      <td><button className="icon-button" aria-label={`Abrir ejecución ${run.id.slice(0, 8)}`} onClick={() => onOpen(run.id)}><ArrowRight size={16} /></button></td>
    </tr>)}</tbody>
  </table></div>;
}

export function ApprovalCard({ item, onUpdate }: { item: Approval; onUpdate: () => void }) {
  const [busy, setBusy] = useState(false);
  const [fault, setFault] = useState('');
  const [choice, setChoice] = useState<'approved' | 'rejected' | null>(null);
  async function submit() {
    if (!choice) return;
    setBusy(true);
    setFault('');
    try {
      await api(`/approvals/${item.id}/decide`, { method: 'POST', body: { decision: choice, payload_hash: item.payload_hash } });
      setChoice(null);
      onUpdate();
    } catch (error) {
      setFault((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <article className="approval-card">
    <div className="approval-heading"><span className="node-icon tone-rose"><ShieldCheck size={20} /></span>
      <div><h2>{item.name ?? 'Revisión pendiente'}</h2><span><Clock3 size={14} /> Vence {storyDate(item.expires_at)}</span></div></div>
    <p>{item.review.message}</p>
    {item.review.effects.map((effect) => <div className="effect-destination" key={effect.node_id}>
      <code>{effect.method}</code><span>{effect.destination}</span></div>)}
    <DetailsJson label="Ver contenido a aprobar" value={item.review.payload} />
    {item.status && item.status !== 'pending' ? <p className="muted">Decisión registrada.</p> : <div className="approval-actions">
      <button className="button button-secondary" onClick={() => setChoice('rejected')}><X size={16} /> Rechazar</button>
      <button className="button button-primary" onClick={() => setChoice('approved')}><Check size={16} /> Aprobar</button>
    </div>}
    {choice && <Modal title={choice === 'approved' ? 'Confirmar aprobación' : 'Confirmar rechazo'} onClose={() => { if (!busy) setChoice(null); }}>
      <p>{choice === 'approved' ? 'La ejecución continuará con el contenido y los destinos detallados.' : 'La ejecución finalizará y los nodos siguientes no se ejecutarán.'}</p>
      {fault && <ErrorBox>{fault}</ErrorBox>}
      <div className="dialog-actions"><button className="button button-secondary" disabled={busy} onClick={() => setChoice(null)}>Volver</button>
        <button className="button button-primary" disabled={busy} onClick={() => void submit()}>{busy ? 'Registrando…' : 'Confirmar decisión'}</button></div>
    </Modal>}
  </article>;
}

function ReconcileCard({ run, labels, onDone }: { run: RunDetail; labels: Record<string, string>; onDone: () => void }) {
  const [choice, setChoice] = useState<'delivered' | 'not_delivered' | null>(null);
  const [busy, setBusy] = useState(false);
  const [fault, setFault] = useState('');
  const effect = run.effects.find((item) => item.status === 'unknown') ?? run.effects[0];
  async function submit() {
    if (!choice) return;
    setBusy(true);
    setFault('');
    try {
      await api(`/runs/${run.id}/reconcile`, { method: 'POST', body: { outcome: choice } });
      setChoice(null);
      onDone();
    } catch (error) {
      setFault((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <article className="approval-card reconcile-card">
    <div className="approval-heading"><span className="node-icon tone-amber"><CircleHelp size={20} /></span>
      <div><h2>Confirmá si el destino recibió el envío</h2><span>{effect ? labels[effect.node_id] ?? effect.node_id : 'Efecto externo'}</span></div></div>
    <p>AgentFlow no pudo confirmar la respuesta del destino. Buscá esta clave de idempotencia en los registros del receptor antes de decidir.</p>
    {effect && <div className="effect-destination"><code>Idempotency-Key</code><span className="mono">{effect.idempotency_key}</span></div>}
    <div className="approval-actions">
      <button className="button button-secondary" disabled={busy} onClick={() => setChoice('not_delivered')}><X size={16} /> No lo recibió</button>
      <button className="button button-primary" disabled={busy} onClick={() => setChoice('delivered')}><Check size={16} /> Lo recibió</button>
    </div>
    {choice && <Modal title={choice === 'delivered' ? 'Confirmar recepción' : 'Confirmar que no se recibió'} onClose={() => { if (!busy) setChoice(null); }}>
      <p>{choice === 'delivered' ? 'El envío queda registrado como entregado y la ejecución continúa con los nodos restantes. Las reejecuciones no volverán a enviarlo.'
        : 'La ejecución termina como fallida. Una reejecución pedirá una nueva aprobación y enviará el contenido con la misma clave de idempotencia.'}</p>
      {fault && <ErrorBox>{fault}</ErrorBox>}
      <div className="dialog-actions"><button className="button button-secondary" disabled={busy} onClick={() => setChoice(null)}>Volver</button>
        <button className="button button-primary" disabled={busy} onClick={() => void submit()}>{busy ? 'Registrando…' : 'Confirmar'}</button></div>
    </Modal>}
  </article>;
}

export function RunPanel({ runId, onBack, onOpen, onChange }: { runId: string; onBack: () => void; onOpen: (id: string) => void; onChange: () => void }) {
  const [run, setRun] = useState<RunDetail | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [progress, setProgress] = useState<RunProgress | null>(null);
  const [fault, setFault] = useState('');
  const [change, setChange] = useState(0);
  const [busy, setBusy] = useState(false);
  const [confirmation, setConfirmation] = useState<'cancel' | 'delete' | null>(null);
  const [replayKey] = useState(() => crypto.randomUUID());
  const active = Boolean(run && isActive(run.status));

  useEffect(() => {
    const abort = new AbortController();
    const options = { signal: abort.signal };
    let timeout: ReturnType<typeof setTimeout> | undefined;
    let interval: ReturnType<typeof setInterval> | undefined;
    let source: EventSource | undefined;
    let cursor = 0;
    let refreshing = false;
    function merge(rows: RunEvent[]) {
      if (!rows.length || abort.signal.aborted) return;
      cursor = Math.max(cursor, rows.at(-1)!.seq);
      setEvents((items) => [...new Map([...items, ...rows].map((item) => [item.seq, item])).values()].sort((a, b) => a.seq - b.seq));
    }
    async function refresh() {
      if (refreshing || abort.signal.aborted) return;
      refreshing = true;
      try {
        const current = await api<RunDetail>(`/runs/${runId}`, options);
        if (abort.signal.aborted) return;
        while (current.event_seq > cursor) {
          const events = await api<RunEvent[]>(`/runs/${runId}/events?after=${cursor}`, options);
          if (!events.length || abort.signal.aborted) break;
          merge(events);
        }
        setRun(current);
        setProgress(current.progress);
        setFault('');
        if (!isActive(current.status)) { source?.close(); clearInterval(interval); }
      } catch (error) {
        if (!abort.signal.aborted) setFault((error as Error).message);
      } finally {
        refreshing = false;
      }
    }
    async function load() {
      try {
        const [current, history] = await Promise.all([
          api<RunDetail>(`/runs/${runId}`, options),
          api<RunEvent[]>(`/runs/${runId}/events`, options),
        ]);
        // The bounded graph can produce more than one event page.
        while (history.length && history[history.length - 1].seq < current.event_seq) {
          const next = await api<RunEvent[]>(`/runs/${runId}/events?after=${history[history.length - 1].seq}`, options);
          if (!next.length) break;
          history.push(...next);
        }
        if (abort.signal.aborted) return;
        setRun(current);
        setProgress(current.progress);
        setEvents(history);
        setFault('');
        void api<{ graph: { nodes: { id: string; label: string }[] } }>(`/versions/${current.version_id}`, options)
          .then((version) => setLabels(Object.fromEntries(version.graph.nodes.map((node) => [node.id, node.label])))).catch(() => {});
        if (isActive(current.status)) {
          cursor = history.at(-1)?.seq ?? 0;
          source = new EventSource(`/api/v1/runs/${runId}/stream?after=${cursor}`);
          source.onmessage = (message) => {
            const event: RunEvent = JSON.parse(message.data);
            if (event.seq <= cursor + 1) merge([event]);
            clearTimeout(timeout);
            timeout = setTimeout(() => void refresh(), 125);
          };
          source.addEventListener('progress', (message) => {
            if (!abort.signal.aborted) setProgress(JSON.parse((message as MessageEvent<string>).data));
          });
          source.onerror = () => { void refresh(); };
          interval = setInterval(() => void refresh(), 2000);
        }
      } catch (error) {
        if (!abort.signal.aborted) setFault((error as Error).message);
      }
    }
    void load();
    return () => { abort.abort(); source?.close(); clearTimeout(timeout); clearInterval(interval); };
  }, [runId, change]);

  async function action(kind: 'cancel' | 'delete' | 'retry') {
    setBusy(true);
    setFault('');
    try {
      if (kind === 'retry') {
        const value = await api<{ run_id: string }>(`/runs/${runId}/retry`, { method: 'POST', body: { idempotency_key: replayKey } });
        onOpen(value.run_id);
      } else if (kind === 'delete') {
        await api(`/runs/${runId}`, { method: 'DELETE' });
        onBack();
      } else {
        await api(`/runs/${runId}/cancel`, { method: 'POST', body: {} });
        setChange((value) => value + 1);
      }
      onChange();
      setConfirmation(null);
    } catch (error) {
      setFault((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!run) return fault ? <ErrorBox>{fault} <button className="text-button" onClick={() => setChange(change + 1)}>Reintentar</button></ErrorBox> : <Loading label="Cargando ejecución…" />;
  return <div className="view run-view">
    <button className="text-button back-link" onClick={onBack}><ArrowLeft size={16} /> Volver al historial</button>
    <div className="view-heading"><div><div className="view-meta"><span className="mono">#{run.id.slice(0, 8)} / v{run.version}</span><Status status={run.status} /></div>
      <h1>{run.name}</h1><p>{storyDate(run.created_at)}</p></div>
      <div className="heading-actions">
        {active ? <button className="button button-secondary" disabled={busy || run.cancel_requested} onClick={() => setConfirmation('cancel')}><Square size={15} /> {run.cancel_requested ? 'Cancelando…' : 'Cancelar'}</button> :
          run.status !== 'unknown' && <><button className="icon-button danger-icon" aria-label="Eliminar ejecución" disabled={busy} onClick={() => setConfirmation('delete')}><Trash2 size={17} /></button>
            <button className="button button-secondary" disabled={busy} onClick={() => void action('retry')}><RefreshCw size={16} /> Reejecutar versión</button></>}
      </div>
    </div>
    {fault && !confirmation && <ErrorBox>{fault}</ErrorBox>}
    {run.error_code && <ErrorBox>{errorText[run.error_code] ?? run.error_code} <small className="mono">{run.error_code}</small></ErrorBox>}
    {run.origin_id && <button className="text-button back-link" onClick={() => onOpen(run.origin_id!)}>Ver corrida original <ArrowRight size={14} /></button>}
    {run.status === 'unknown' && <ReconcileCard run={run} labels={labels} onDone={() => { setChange((value) => value + 1); onChange(); }} />}
    {run.approvals.filter((item) => item.status === 'pending').map((item) =>
      <ApprovalCard item={item} key={item.id} onUpdate={() => { setChange((value) => value + 1); onChange(); }} />)}
    <div className="run-grid">
      <section className="panel timeline-panel"><div className="panel-heading"><Activity size={17} /><h2>Eventos</h2><small>{events.length}</small></div>
        {active && progress && <div className="live-output" aria-live="polite">
          <p><Sparkles size={15} /> <strong>Generando · {labels[progress.node_id] ?? progress.node_id}</strong><small>{progress.tokens} tokens</small></p>
          <pre>{progress.text}</pre></div>}
        <ol className="timeline">{events.map((event) => <li key={event.seq}>
          <span className="event-point" data-outcome={event.type.split('.').at(-1)} /><div><strong>{eventLabels[event.type] ?? event.type}</strong>
            {event.node_id && <small>{labels[event.node_id] ?? event.node_id}{event.attempt && ` · intento ${event.attempt}`}</small>}
            {event.data.code && <small>{errorText[String(event.data.code)] ?? String(event.data.code)}</small>}
            {event.data.model && <small className="mono">{String(event.data.model)} · {String(event.data.duration_ms)} ms · {String(event.data.output_tokens ?? '—')} tokens</small>}
          </div><time>{storyDate(event.created_at)}</time>
        </li>)}</ol>
      </section>
      <section className="panel"><div className="panel-heading"><FileJson size={17} /><h2>Datos de ejecución</h2></div>
        <div className="panel-body"><DetailsJson label="Entrada" value={run.input} />
          {run.status === 'succeeded' && <DetailsJson label="Resultado" value={run.result} />}
          {run.artifacts.map((artifact) => <p className="artifact" key={artifact.node_id}><span>{labels[artifact.node_id] ?? artifact.node_id}</span><code title={artifact.sha256}>SHA-256 {artifact.sha256.slice(0, 14)}…</code></p>)}
          {run.attempts.length > 0 && <DetailsJson label="Detalle de nodos" value={run.attempts} />}
        </div>
      </section>
    </div>
    {confirmation && <Modal title={confirmation === 'cancel' ? 'Cancelar ejecución' : 'Eliminar ejecución'} onClose={() => { if (!busy) setConfirmation(null); }}>
      <p>{confirmation === 'cancel' ? 'Se detendrán los nodos pendientes. Un efecto en curso puede requerir reconciliación.' : 'Se eliminarán la entrada, los eventos, las aprobaciones y los resultados de esta ejecución.'}</p>
      {fault && <ErrorBox>{fault}</ErrorBox>}
      <div className="dialog-actions"><button className="button button-secondary" disabled={busy} onClick={() => setConfirmation(null)}>Volver</button>
        <button className="button button-primary" disabled={busy} onClick={() => void action(confirmation)}>{busy ? 'Procesando…' : 'Confirmar'}</button></div>
    </Modal>}
  </div>;
}
