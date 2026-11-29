'use client';

import { useEffect, useState, type FormEvent } from 'react';
import { Activity, Archive, ArrowUpRight, CheckCircle2, ChevronDown, CircleDot, GitBranch, Layers, Play, Save, Trash2, Upload } from 'lucide-react';
import { api, ApiError, storyDate, type Connector, type Credential, type Graph, type RunSummary, type Version, type Workflow } from '../lib/api';
import { Editor } from './editor';
import { RunTable } from './runs';
import { Empty, ErrorBox, Loading, Modal } from './ui';

function ExecuteDialog({ workflow, onClose, onRun }: { workflow: Workflow; onClose: () => void; onRun: (id: string) => void }) {
  const runnable = workflow.versions.filter((item) => !item.archived_at);
  const [version, setVersion] = useState(runnable[0]?.id);
  const [input, setInput] = useState(() => JSON.stringify(
    workflow.draft.nodes.some((node) => node.id === 'classify') ?
      { ticket: 'El sistema de pagos está caído para todos los usuarios.', priority: 'critical' } : {}, null, 2));
  const [busy, setBusy] = useState(false);
  const [fault, setFault] = useState('');
  const [idempotency, setIdempotency] = useState(() => crypto.randomUUID());
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFault('');
    let parsed;
    try {
      parsed = JSON.parse(input);
    } catch {
      setFault('La entrada debe ser JSON válido.');
      return;
    }
    setBusy(true);
    try {
      const result = await api<{ run_id: string }>(`/versions/${version}/runs`, { method: 'POST', body: { input: parsed, idempotency_key: idempotency } });
      onRun(result.run_id);
    } catch (error) {
      setFault((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function changeInput(value: string) { setInput(value); setIdempotency(crypto.randomUUID()); }
  return <Modal title="Ejecutar flujo" onClose={() => { if (!busy) onClose(); }}>
    <form onSubmit={(event) => void submit(event)} className="dialog-form">
      <label className="field"><span>Versión publicada</span><select disabled={busy} value={version} onChange={(event) => {
        setVersion(event.target.value); setIdempotency(crypto.randomUUID());
      }}>{runnable.map((item) => <option value={item.id} key={item.id}>Versión {item.number}</option>)}</select></label>
      <label className="field"><span>Entrada JSON</span><textarea className="code-input" rows={8} spellCheck={false} value={input} disabled={busy}
        onChange={(event) => changeInput(event.target.value)} required /></label>
      {fault && <ErrorBox>{fault}</ErrorBox>}
      <div className="dialog-actions"><button type="button" className="button button-secondary" disabled={busy} onClick={onClose}>Volver</button>
        <button type="submit" className="button button-primary" disabled={busy}><Play size={15} />{busy ? 'Enviando…' : 'Iniciar ejecución'}</button></div>
    </form>
  </Modal>;
}

function VersionsPanel({ workflow, onArchived }: { workflow: Workflow; onArchived: (version: Version) => void }) {
  const [target, setTarget] = useState<Version | null>(null);
  const [busy, setBusy] = useState(false);
  const [fault, setFault] = useState('');
  async function archive() {
    if (!target) return;
    setBusy(true);
    setFault('');
    try {
      onArchived(await api<Version>(`/versions/${target.id}/archive`, { method: 'POST', body: {} }));
      setTarget(null);
    } catch (error) {
      setFault((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <section className="recent panel"><div className="panel-heading"><Layers size={17} /><h2>Versiones publicadas</h2><small>{workflow.versions.length}</small></div>
    <div className="panel-body">{workflow.versions.length ? <div className="version-list">{workflow.versions.map((item) =>
      <div className="version-row" key={item.id} data-archived={Boolean(item.archived_at)}>
        <span className="version-pill">v{item.number}</span>
        <span>{item.archived_at ? 'Archivada' : 'Publicada'} <small>· {storyDate(item.archived_at ?? item.published_at)}</small></span>
        {!item.archived_at && <button className="text-button" onClick={() => { setFault(''); setTarget(item); }}><Archive size={15} /> Archivar</button>}
      </div>)}</div> : <p className="muted">Publicá el flujo para crear su primera versión inmutable.</p>}</div>
    {target && <Modal title={`Archivar versión ${target.number}`} onClose={() => { if (!busy) setTarget(null); }}>
      <p>La versión y su historial se conservan, pero ya no admitirá nuevas ejecuciones ni reejecuciones. Esta acción no se puede deshacer.</p>
      {fault && <ErrorBox>{fault}</ErrorBox>}
      <div className="dialog-actions"><button className="button button-secondary" disabled={busy} onClick={() => setTarget(null)}>Volver</button>
        <button className="button button-primary" disabled={busy} onClick={() => void archive()}>{busy ? 'Archivando…' : 'Archivar versión'}</button></div>
    </Modal>}
  </section>;
}

export function WorkflowView({ id, model, onOpenRun, onRecent, onUpdate, onDirty, onAuthRequired, onDeleted }: {
  id: string; model: string; onOpenRun: (id: string) => void; onRecent: () => void; onUpdate: () => void;
  onDirty: (dirty: boolean) => void; onAuthRequired: () => void; onDeleted: () => void;
}) {
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [recent, setRecent] = useState<RunSummary[]>([]);
  const [integrations, setIntegrations] = useState<{ connectors: Connector[]; credentials: Credential[] }>({ connectors: [], credentials: [] });
  const [selected, setSelected] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [valid, setValid] = useState(false);
  const [invalidJson, setInvalidJson] = useState<string[]>([]);
  const [fault, setFault] = useState('');
  const [notice, setNotice] = useState('');
  const [errors, setErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [load, setLoad] = useState(0);
  const [run, setRun] = useState(false);
  const [rename, setRename] = useState(false);
  const [metadata, setMetadata] = useState({ name: '', description: '' });
  const [removing, setRemoving] = useState(false);
  const [removeFault, setRemoveFault] = useState('');

  async function remove() {
    setBusy(true);
    setRemoveFault('');
    try {
      await api(`/workflows/${id}`, { method: 'DELETE' });
      setDirty(false);
      onDirty(false);
      onDeleted();
    } catch (error) {
      setRemoveFault((error as Error).message);
      setBusy(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    api<Workflow>(`/workflows/${id}`, options).then((value) => {
      setWorkflow(value);
      setSelected(value.draft.nodes.find((item) => item.type === 'llm')?.id ?? value.draft.nodes[0]?.id ?? null);
      setFault('');
      setDirty(false);
      setInvalidJson([]);
      onDirty(false);
    }).catch((error) => {
      if (!controller.signal.aborted) {
        if (error instanceof ApiError && error.status === 401) onAuthRequired();
        else setFault(error.message);
      }
    });
    void api<RunSummary[]>(`/runs?workflow_id=${id}&limit=3`, options).then(setRecent).catch(() => {});
    void Promise.all([api<Connector[]>('/connectors', options), api<Credential[]>('/credentials', options)])
      .then(([connectors, credentials]) => setIntegrations({ connectors, credentials })).catch(() => {});
    return () => controller.abort();
  }, [id, load, onDirty, onAuthRequired]);

  function edit(value: Workflow, resetValidation = true) {
    setWorkflow(value);
    setDirty(true);
    onDirty(true);
    setNotice('');
    if (resetValidation) { setValid(false); setErrors([]); }
  }

  async function save(intent: 'save' | 'validate' | 'publish') {
    if (!workflow || busy) return;
    if (invalidJson.length) { setFault('Corregí el JSON del nodo antes de continuar.'); return; }
    setBusy(true);
    setFault('');
    setNotice('');
    setErrors([]);
    let revision = workflow.revision;
    try {
      if (dirty) {
        const saved = await api<{ revision: number }>(`/workflows/${id}/draft`, { method: 'PUT',
          body: { revision, graph: workflow.draft, name: workflow.name, description: workflow.description } });
        revision = saved.revision;
        setWorkflow({ ...workflow, revision });
        setDirty(false);
        onDirty(false);
        onUpdate();
      }
      if (intent === 'save') setNotice('Borrador guardado.');
      if (intent === 'validate') {
        const checked = await api<{ valid: boolean; errors: string[] }>(`/workflows/${id}/validate`, { method: 'POST', body: { revision } });
        setValid(checked.valid);
        setErrors(checked.errors);
        if (checked.valid) setNotice('El grafo es válido.');
      }
      if (intent === 'publish') {
        const result = await api<Version>(`/workflows/${id}/publish`, { method: 'POST', body: { revision } });
        setWorkflow({ ...workflow, revision, versions: [result, ...workflow.versions.filter((version) => version.id !== result.id)] });
        setValid(true);
        setNotice(`Versión ${result.number} publicada.`);
        onUpdate();
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onAuthRequired();
      else if (error instanceof ApiError && Array.isArray(error.details) && error.details.every((item) => typeof item === 'string')) setErrors(error.details);
      else setFault((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!workflow) return fault ? <Empty icon={<GitBranch size={24} />} title="Flujo no disponible" detail={fault}
    action={<button className="button button-secondary" onClick={() => setLoad(load + 1)}>Reintentar</button>} /> : <Loading label="Cargando flujo…" />;
  const newest = workflow.versions[0];
  const runnable = workflow.versions.find((item) => !item.archived_at);
  const published = newest?.revision === workflow.revision && !newest.archived_at && !dirty;
  return <div className="view workflow-view">
    <div className="view-heading">
      <div className="workflow-title"><div className="view-meta"><GitBranch size={14} /> Flujo de trabajo</div>
        <div className="title-row"><h1>{workflow.name}</h1><button className="icon-button edit-title" aria-label="Editar nombre y descripción" disabled={busy}
          onClick={() => { setMetadata({ name: workflow.name, description: workflow.description }); setRename(true); }}><ChevronDown size={18} /></button></div>
        {workflow.description && <p>{workflow.description}</p>}
      </div>
      <div className="heading-actions">
        <button className="button button-secondary save-button" disabled={busy || !dirty} onClick={() => void save('save')}><Save size={16} /> Guardar</button>
        <button className="button button-secondary" disabled={busy} onClick={() => void save('validate')}><CheckCircle2 size={16} /> Validar</button>
        <button className="button button-secondary" disabled={busy || published} onClick={() => void save('publish')}><Upload size={16} /> Publicar</button>
        <button className="button button-primary" disabled={busy || !runnable || dirty || invalidJson.length > 0}
          title={dirty ? 'Guardá el borrador antes de ejecutar' : runnable ? 'Ejecutar una versión publicada' : 'Publicá el flujo para ejecutarlo'}
          onClick={() => setRun(true)}><Play size={15} fill="currentColor" /> Ejecutar</button>
      </div>
    </div>
    <div className="workflow-state"><span><CircleDot size={14} /> {dirty ? 'Cambios sin guardar' : published ? 'Publicado' : 'Borrador'}</span>
      {runnable && <span className="version-pill">v{runnable.number}</span>}
      {busy && <span role="status">Procesando…</span>}
      {notice && <span className="notice" role="status"><CheckCircle2 size={14} />{notice}</span>}
    </div>
    {fault && <ErrorBox>{fault} {dirty && <button className="text-button" type="button" onClick={() => {
      if (window.confirm('¿Descartar los cambios locales y recargar el flujo?')) setLoad(load + 1);
    }}>Recargar</button>}</ErrorBox>}
    <div inert={busy}><Editor graph={workflow.draft} selected={selected} setSelected={(value) => {
      if (!invalidJson.length || value === selected) setSelected(value);
      else setFault('Corregí el JSON del nodo seleccionado antes de cambiarlo.');
    }} updateGraph={(graph: Graph) => edit({ ...workflow, draft: graph })}
      model={model} {...integrations} valid={valid} errors={errors} published={runnable ? `Versión ${runnable.number}` : null}
      onValidity={(key, isValid) => {
        setInvalidJson((items) => isValid ? items.filter((item) => item !== key) : [...new Set([...items, key])]);
        if (isValid) setFault('');
        if (!isValid) onDirty(true);
      }} /></div>
    <section className="recent panel"><div className="panel-heading"><Activity size={17} /><h2>Ejecuciones recientes</h2>
      <button className="text-button" onClick={onRecent}>Ver historial <ArrowUpRight size={15} /></button></div>
      <RunTable rows={recent} onOpen={onOpenRun} compact />
    </section>
    <VersionsPanel workflow={workflow} onArchived={(archived) => {
      setWorkflow({ ...workflow, versions: workflow.versions.map((item) => item.id === archived.id ? archived : item) });
      onUpdate();
    }} />
    {run && <ExecuteDialog workflow={workflow} onClose={() => setRun(false)} onRun={(value) => { setRun(false); onOpenRun(value); }} />}
    {rename && <Modal title="Editar flujo" onClose={() => setRename(false)}><form className="dialog-form" onSubmit={(event) => {
      event.preventDefault();
      if (!metadata.name.trim()) return;
      edit({ ...workflow, name: metadata.name.trim(), description: metadata.description }, false);
      setRename(false);
    }}>
      <label className="field"><span>Nombre</span><input required maxLength={80} value={metadata.name} onChange={(event) => setMetadata({ ...metadata, name: event.target.value })} /></label>
      <label className="field"><span>Descripción</span><textarea rows={3} maxLength={300} value={metadata.description} onChange={(event) => setMetadata({ ...metadata, description: event.target.value })} /></label>
      <div className="dialog-actions"><button className="button button-primary" type="submit">Aplicar cambios</button></div>
      <div className="danger-zone"><p>Eliminar el flujo borra su borrador, sus versiones y todas sus ejecuciones, eventos y resultados.</p>
        <button type="button" className="button button-secondary button-danger" onClick={() => { setRename(false); setRemoveFault(''); setRemoving(true); }}>
          <Trash2 size={15} /> Eliminar flujo</button></div>
    </form></Modal>}
    {removing && <Modal title="Eliminar flujo" onClose={() => { if (!busy) setRemoving(false); }}>
      <p>Se eliminarán <strong>{workflow.name}</strong>, {workflow.versions.length === 1 ? 'su versión publicada' : `sus ${workflow.versions.length} versiones`} y su historial de ejecuciones. Esta acción no se puede deshacer.</p>
      {removeFault && <ErrorBox>{removeFault}</ErrorBox>}
      <div className="dialog-actions"><button className="button button-secondary" disabled={busy} onClick={() => setRemoving(false)}>Volver</button>
        <button className="button button-primary" disabled={busy} onClick={() => void remove()}>{busy ? 'Eliminando…' : 'Eliminar definitivamente'}</button></div>
    </Modal>}
  </div>;
}
