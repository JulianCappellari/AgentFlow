'use client';

import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import {
  Activity, ArrowDownToLine, ArrowRight, ChevronRight, Cpu, GitBranch, History, KeyRound, LogOut,
  Plug, Plus, ShieldCheck, Sparkles, Trash2, Workflow as FlowIcon, Zap,
} from 'lucide-react';
import { api, ApiError, storyDate, type Approval, type Connector, type Credential, type ModelHealth, type RunSummary, type WorkflowSummary } from '../lib/api';
import { ApprovalCard, RunPanel, RunTable } from './runs';
import { Brand, Empty, ErrorBox, Loading, Modal } from './ui';
import { WorkflowView } from './workflow-view';

type Page = { type: 'workflows' | 'runs' | 'approvals' | 'integrations' } | { type: 'workflow' | 'run'; id: string };
type Session = { operator: string; model: string };

function currentPage(): Page {
  const [section, id] = window.location.hash.slice(1).split('/');
  if (id && /^[0-9a-f-]{36}$/i.test(id)) {
    if (section === 'workflow' || section === 'run') return { type: section, id };
  }
  if (section === 'runs' || section === 'approvals' || section === 'integrations') return { type: section };
  return { type: 'workflows' };
}

function route(page: Page) {
  return `#${page.type}${'id' in page ? `/${page.id}` : ''}`;
}

function LoginPage({ onLogin }: { onLogin: (session: Session) => void }) {
  const [key, setKey] = useState('');
  const [fault, setFault] = useState('');
  const [busy, setBusy] = useState(false);
  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setFault('');
    try {
      await api('/session', { method: 'POST', body: { key: key.trim() } });
      onLogin(await api<Session>('/session'));
    } catch (error) {
      setFault((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <main className="login-page">
    <section className="login-form-side">
      <Brand />
      <div className="login-content">
        <div className="login-symbol"><KeyRound size={25} /></div>
        <h1>Entrá a tu espacio.</h1>
        <p>Usá la clave local que generó AgentFlow para abrir el estudio.</p>
        <form className="dialog-form" onSubmit={(event) => void signIn(event)}>
          <label className="field"><span>Clave de acceso</span><input value={key} type="password" autoComplete="current-password"
            maxLength={512} onChange={(event) => setKey(event.target.value)} required /></label>
          {fault && <ErrorBox>{fault}</ErrorBox>}
          <button className="button button-primary" disabled={busy} type="submit">{busy ? 'Ingresando…' : 'Ingresar'}<ArrowRight size={18} /></button>
        </form>
        <p className="login-hint">Encontrás la clave como <code>AGENTFLOW_ACCESS_KEY</code> en el archivo <code>.env</code>.</p>
      </div>
      <div className="login-footer"><i /> Espacio de trabajo local</div>
    </section>
    <section className="login-visual" aria-label="Ejemplo de un flujo">
      <div className="login-flow"><div className="login-flow-line" />
        <div className="login-node"><span className="node-icon tone-teal"><Zap size={20} /></span><div><strong>Entrada</strong><small>Disparador manual</small></div></div>
        <div className="login-node login-node-model"><span className="node-icon tone-purple"><Sparkles size={20} /></span><div><strong>Clasificar ticket</strong><small>Modelo local</small></div></div>
        <div className="login-node"><span className="node-icon tone-rose"><ShieldCheck size={20} /></span><div><strong>Aprobar resultado</strong><small>Revisión humana</small></div></div>
      </div>
      <div className="login-caption"><h2>Estudio de automatización</h2><p>Conectá datos, IA local y decisiones humanas en un mismo flujo.</p></div>
    </section>
  </main>;
}

function NewWorkflow({ onClose, created, preset }: { onClose: () => void; created: (id: string) => void; preset: string }) {
  const base = preset === 'support_ai' ? 'Clasificación de soporte con IA' : preset === 'support_demo' ? 'Clasificación de soporte' : '';
  const [template, setTemplate] = useState(preset);
  const [name, setName] = useState(base);
  const [description, setDescription] = useState('');
  const [fault, setFault] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFault('');
    setBusy(true);
    try {
      const next = await api<{ id: string }>('/workflows', { method: 'POST', body: { name, description, template } });
      created(next.id);
    } catch (error) {
      setFault((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <Modal title="Nuevo flujo" onClose={() => { if (!busy) onClose(); }}>
    <form className="dialog-form" onSubmit={(event) => void submit(event)}>
      <label className="field"><span>Plantilla</span><select value={template} onChange={(event) => {
        const next = event.target.value;
        setTemplate(next);
        if (!name || name === 'Clasificación de soporte' || name === 'Clasificación de soporte con IA') {
          setName(next === 'support_ai' ? 'Clasificación de soporte con IA' : next === 'support_demo' ? 'Clasificación de soporte' : '');
        }
      }}><option value="blank">Flujo en blanco</option><option value="support_demo">Soporte · demostración sin modelo</option>
        <option value="support_ai">Soporte · modelo local</option></select></label>
      <label className="field"><span>Nombre</span><input value={name} onChange={(event) => setName(event.target.value)} maxLength={80} required /></label>
      <label className="field"><span>Descripción</span><textarea value={description} maxLength={300} rows={3} onChange={(event) => setDescription(event.target.value)} /></label>
      {fault && <ErrorBox>{fault}</ErrorBox>}
      <div className="dialog-actions"><button type="button" className="button button-secondary" disabled={busy} onClick={onClose}>Cancelar</button>
        <button type="submit" className="button button-primary" disabled={busy}>{busy ? 'Creando…' : 'Crear flujo'}</button></div>
    </form>
  </Modal>;
}

function Records({ kind, onOpen }: { kind: 'runs' | 'approvals'; onOpen: (id: string) => void }) {
  const [rows, setRows] = useState<(RunSummary | Approval)[] | null>(null);
  const [fault, setFault] = useState('');
  const [page, setPage] = useState(0);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    void api<(RunSummary | Approval)[]>(`/${kind}?offset=${page * 50}`, { signal: abort.signal }).then((items) => {
      setRows(items);
      setFault('');
    }).catch((error) => { if (!abort.signal.aborted) setFault(error.message); });
    return () => abort.abort();
  }, [kind, page, revision]);
  const approvals = kind === 'approvals';
  return <div className="view">
    <div className="view-heading"><div><h1>{approvals ? 'Aprobaciones' : 'Ejecuciones'}</h1>
      <p>{approvals ? 'Revisá las acciones que esperan una decisión.' : 'Consultá el estado, los intentos y los resultados de tus flujos.'}</p></div>
      <button className="button button-secondary" onClick={() => setRevision(revision + 1)}>Actualizar</button></div>
    {fault && <ErrorBox>{fault}</ErrorBox>}
    {!rows && !fault && <Loading />}
    {rows && (approvals ? (rows.length ? <div className="approval-list">{(rows as Approval[]).map((item) => <div key={item.id}>
      <ApprovalCard item={item} onUpdate={() => setRevision(revision + 1)} />
      {item.run_id && <button className="text-button record-link" onClick={() => onOpen(item.run_id!)}>Ver ejecución <ArrowRight size={15} /></button>}
    </div>)}</div> : <Empty icon={<ShieldCheck size={25} />} title="Bandeja al día" detail="Las solicitudes pendientes llegan a esta bandeja." />) :
      <div className="panel"><RunTable rows={rows as RunSummary[]} onOpen={onOpen} /></div>)}
    {(page > 0 || rows?.length === 50) && <div className="pagination"><button className="button button-secondary" disabled={!page}
      onClick={() => { setRows(null); setPage(page - 1); }}>Anterior</button><span>Página {page + 1}</span><button className="button button-secondary"
      disabled={rows?.length !== 50} onClick={() => { setRows(null); setPage(page + 1); }}>Siguiente</button></div>}
  </div>;
}

function Integrations({ model }: { model: string }) {
  const [health, setHealth] = useState<ModelHealth | null>(null);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [credentials, setCredentials] = useState<Credential[]>([]);
  const [fault, setFault] = useState('');
  const [revision, setRevision] = useState(0);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ name: '', token: '', connector: '' });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    const options = { signal: abort.signal };
    void Promise.all([api<ModelHealth>('/models', options), api<Connector[]>('/connectors', options), api<Credential[]>('/credentials', options)])
      .then(([nextHealth, nextConnectors, nextCredentials]) => {
        setHealth(nextHealth); setConnectors(nextConnectors); setCredentials(nextCredentials); setFault('');
      }).catch((error) => { if (!abort.signal.aborted) setFault(error.message); });
    return () => abort.abort();
  }, [revision]);
  async function removeCredential(item: Credential) {
    if (!window.confirm(`¿Eliminar la credencial ${item.name}? Los nodos HTTP que la usen dejarán de enviarse.`)) return;
    setBusy(true);
    setFault('');
    try { await api(`/credentials/${item.id}`, { method: 'DELETE' }); setRevision(revision + 1); }
    catch (error) { setFault((error as Error).message); }
    finally { setBusy(false); }
  }
  return <div className="view">
    <div className="view-heading"><div><h1>Integraciones</h1><p>Gestioná la inferencia local y los destinos HTTP autorizados.</p></div></div>
    {fault && !adding && <ErrorBox>{fault}</ErrorBox>}
    <div className="integration-grid">
      <section className="panel"><div className="panel-heading"><Cpu size={18} /><h2>Ollama</h2><button className="text-button"
        onClick={() => { setHealth(null); setRevision(revision + 1); }}>Comprobar</button></div>
        <div className="panel-body">
          {!health && !fault && <Loading label="Consultando Ollama…" />}
          {health && <><p className="provider-status"><i data-ready={health.available} />{health.available ? 'Disponible' : 'Sin conexión'}</p>
            <p className="muted">Modelo predeterminado <code>{model}</code></p>
            {health.models.map((item) => <div key={item.name} className="integration-row"><code>{item.name}</code><span>{item.quantization}</span></div>)}
            {!health.available && <p className="muted">Abrí Ollama en Windows o ejecutá <code>ollama serve</code>.</p>}</>}
        </div></section>
      <section className="panel"><div className="panel-heading"><Plug size={18} /><h2>Conectores HTTP</h2></div><div className="panel-body">
        {connectors.length ? connectors.map((item) => <div key={item.name} className="integration-row"><strong>{item.name}</strong><code>{item.destination}</code></div>) :
          <p className="muted">Agregá destinos HTTPS en <code>AGENTFLOW_CONNECTORS</code> dentro de <code>.env</code> y reiniciá AgentFlow.</p>}
      </div></section>
      <section className="panel"><div className="panel-heading"><KeyRound size={18} /><h2>Credenciales</h2>
        <button className="text-button" disabled={!connectors.length} onClick={() => { setFault(''); setForm({ name: '', token: '', connector: '' }); setAdding(true); }}><Plus size={16} /> Agregar</button></div>
        <div className="panel-body">{credentials.length ? credentials.map((item) => <div key={item.id} className="integration-row"><strong>{item.name}</strong>
          <span className="credential-meta">{item.connector} <button className="icon-button danger-icon" aria-label={`Eliminar credencial ${item.name}`} disabled={busy}
            onClick={() => void removeCredential(item)}><Trash2 size={15} /></button></span></div>) :
          <p className="muted">Las credenciales quedan cifradas en la base local y asociadas a su destino.</p>}</div>
      </section>
    </div>
    {adding && <Modal title="Nueva credencial" onClose={() => { if (!busy) setAdding(false); }}>
      <form className="dialog-form" onSubmit={async (event) => {
        event.preventDefault(); setBusy(true); setFault('');
        try { await api('/credentials', { method: 'POST', body: form }); setAdding(false); setForm({ name: '', token: '', connector: '' }); setRevision(revision + 1); }
        catch (error) { setFault((error as Error).message); }
        finally { setBusy(false); }
      }}>
        <label className="field"><span>Conector</span><select required value={form.connector} onChange={(event) => setForm({ ...form, connector: event.target.value })}>
          <option value="">Elegí el destino</option>{connectors.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
        </select></label>
        <label className="field"><span>Nombre</span><input required maxLength={80} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
        <label className="field"><span>Token Bearer</span><input type="password" autoComplete="off" required maxLength={2048} value={form.token}
          onChange={(event) => setForm({ ...form, token: event.target.value })} /></label>
        {fault && <ErrorBox>{fault}</ErrorBox>}
        <div className="dialog-actions"><button className="button button-primary" disabled={busy} type="submit">Guardar credencial</button></div>
      </form>
    </Modal>}
  </div>;
}

const navigation = [
  { type: 'runs', title: 'Ejecuciones', compact: 'Historial', icon: History },
  { type: 'approvals', title: 'Aprobaciones', compact: 'Revisiones', icon: ShieldCheck },
  { type: 'integrations', title: 'Integraciones', compact: 'Conexiones', icon: Plug },
] as const;

export function Studio() {
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  const [page, setPage] = useState<Page>({ type: 'workflows' });
  const [workflows, setWorkflows] = useState<WorkflowSummary[]>([]);
  const [pending, setPending] = useState(0);
  const [preset, setPreset] = useState<string | null>(null);
  const [fault, setFault] = useState('');
  const [loaded, setLoaded] = useState(false);
  const [more, setMore] = useState(true);
  const dirty = useRef(false);
  const current = useRef<Page>({ type: 'workflows' });
  const loggedOut = useCallback(() => { dirty.current = false; setSession(null); }, []);
  const setDirty = useCallback((value: boolean) => { dirty.current = value; }, []);
  const update = useCallback(() => {
    void Promise.all([api<WorkflowSummary[]>('/workflows'), api<Approval[]>('/approvals')]).then(([items, approvals]) => {
      setWorkflows(items); setPending(approvals.length); setMore(items.length === 50); setLoaded(true); setFault('');
    }).catch((error) => {
      if (error instanceof ApiError && error.status === 401) loggedOut();
      else setFault((error as Error).message);
    });
  }, [loggedOut]);

  useEffect(() => {
    let active = true;
    const readPage = () => {
      const next = currentPage();
      if (route(next) === route(current.current)) return;
      if (dirty.current && !window.confirm('¿Salir del editor y descartar los cambios sin guardar?')) {
        window.history.replaceState(null, '', route(current.current));
        return;
      }
      dirty.current = false;
      current.current = next;
      setPage(next);
    };
    const unload = (event: BeforeUnloadEvent) => {
      if (dirty.current) { event.preventDefault(); event.returnValue = ''; }
    };
    readPage();
    window.addEventListener('hashchange', readPage);
    window.addEventListener('beforeunload', unload);
    api<Session>('/session').then((value) => { if (active) setSession(value); }).catch(() => { if (active) loggedOut(); });
    return () => {
      active = false;
      window.removeEventListener('hashchange', readPage);
      window.removeEventListener('beforeunload', unload);
    };
  }, [loggedOut]);

  useEffect(() => { if (session) update(); }, [session, update]);

  function navigate(next: Page) {
    if (route(next) !== route(current.current)) window.location.assign(route(next));
    if (next.type === 'approvals' || next.type === 'workflows') update();
  }
  function goRun(id: string) { navigate({ type: 'run', id }); }
  async function logout() {
    if (dirty.current && !window.confirm('¿Cerrar la sesión y descartar los cambios sin guardar?')) return;
    try { await api('/session', { method: 'DELETE' }); loggedOut(); }
    catch (error) {
      if (error instanceof ApiError && error.status === 401) loggedOut();
      else setFault((error as Error).message);
    }
  }

  if (session === undefined) return <main className="center-page"><Brand /><Loading /></main>;
  if (!session) return <LoginPage onLogin={setSession} />;
  const active = page.type === 'workflow' ? 'workflows' : page.type === 'run' ? 'runs' : page.type;
  const workflowTitle = page.type === 'workflow' ? workflows.find((item) => item.id === page.id)?.name : null;
  const activeTitle = navigation.find((item) => item.type === active)?.title ?? 'Flujos';
  return <div className="studio">
    <a className="skip" href="#workspace-content" onClick={(event) => { event.preventDefault(); document.getElementById('workspace-content')?.focus(); }}>Ir al contenido</a>
    <aside className="sidebar">
      <Brand />
      <nav aria-label="Navegación principal">
        <div className="flow-index">
          <div className="index-heading">
            <a className="rail-link index-link" href="#workflows"
              aria-current={page.type === 'workflows' ? 'page' : page.type === 'workflow' ? 'location' : undefined}
              data-section-active={active === 'workflows'} onClick={update}>Flujos</a>
            <button type="button" className="rail-icon index-add" aria-label="Crear flujo" title="Crear flujo"
              onClick={() => setPreset('blank')}><Plus size={16} strokeWidth={1.8} /></button>
          </div>
          {workflows.length > 0 && <ul className="index-flows" aria-label="Flujos recientes">
            {workflows.slice(0, 7).map((item) => <li key={item.id}>
              <a href={route({ type: 'workflow', id: item.id })} className="index-flow"
                title={item.version ? `${item.name} · versión ${item.version}` : `${item.name} · borrador`}
                aria-current={page.type === 'workflow' && page.id === item.id ? 'page' : undefined}>
                <span>{item.name}</span>
                {item.version && <small aria-label={`Versión ${item.version}`}>v{item.version}</small>}
              </a>
            </li>)}
          </ul>}
        </div>
        <div className="rail-operations">
          {navigation.map((item) => <a key={item.type} className="rail-link" href={route({ type: item.type })} title={item.title}
            aria-label={item.type === 'approvals' && pending > 0 ? `${item.title}, ${pending} pendientes` : item.title}
            aria-current={page.type === item.type ? 'page' : active === item.type ? 'location' : undefined}
            data-section-active={active === item.type} onClick={item.type === 'approvals' ? update : undefined}>
            <item.icon size={16} strokeWidth={1.7} aria-hidden="true" />
            <span className="rail-label">{item.title}</span><span className="rail-compact">{item.compact}</span>
            {item.type === 'approvals' && pending > 0 && <small className="rail-count" title={`${pending} pendientes`}>{pending}</small>}
          </a>)}
        </div>
      </nav>
      <div className="rail-session">
        <span>{session.operator}</span>
        <button className="rail-icon" type="button" aria-label="Cerrar sesión" title="Cerrar sesión" onClick={() => void logout()}><LogOut size={16} strokeWidth={1.7} /></button>
      </div>
    </aside>
    <main className="workspace" id="workspace-content" tabIndex={-1}>
      <header className="topbar"><div className="breadcrumb">
        {workflowTitle ? <><a href="#workflows" onClick={update}>Flujos</a><ChevronRight size={14} /><strong>{workflowTitle}</strong></>
          : <strong>{activeTitle}</strong>}</div>
        <button className="button top-new" onClick={() => setPreset('blank')}><Plus size={17} /> Nuevo flujo</button>
      </header>
      {fault && <div className="global-error"><ErrorBox>{fault} <button className="text-button" onClick={update}>Reintentar</button></ErrorBox></div>}
      {page.type === 'workflow' && <WorkflowView key={page.id} id={page.id} model={session.model} onOpenRun={goRun} onRecent={() => navigate({ type: 'runs' })}
        onUpdate={update} onDirty={setDirty} onAuthRequired={loggedOut} onDeleted={() => { setDirty(false); navigate({ type: 'workflows' }); }} />}
      {page.type === 'run' && <RunPanel key={page.id} runId={page.id} onOpen={goRun} onBack={() => navigate({ type: 'runs' })} onChange={update} />}
      {(page.type === 'runs' || page.type === 'approvals') && <Records key={page.type} kind={page.type} onOpen={goRun} />}
      {page.type === 'integrations' && <Integrations model={session.model} />}
      {page.type === 'workflows' && <div className="view library-view">
        <div className="view-heading"><div><h1>Tus flujos</h1><p>Diseñá y ejecutá automatizaciones con datos, reglas e IA local.</p></div>
          <button className="button button-primary" onClick={() => setPreset('blank')}><Plus size={17} /> Crear flujo</button></div>
        {!loaded && !fault && <Loading />}
        {workflows.length > 0 && <div className="workflows-grid">{workflows.map((item) =>
          <button type="button" className="workflow-card" key={item.id} onClick={() => navigate({ type: 'workflow', id: item.id })}>
            <span className="node-icon tone-purple"><GitBranch size={19} /></span><ArrowRight className="card-arrow" size={17} />
            <strong>{item.name}</strong>{item.description && <p>{item.description}</p>}
            <small>{item.node_count} nodos · {item.version ? `Versión ${item.version}` : 'Borrador'}</small>
            <span className="card-time">{storyDate(item.updated_at)}</span>
          </button>)}</div>}
        {workflows.length > 0 && more && <button className="button button-secondary more-button" onClick={() => {
          void api<WorkflowSummary[]>(`/workflows?offset=${workflows.length}`).then((items) => {
            setWorkflows([...workflows, ...items]); setMore(items.length === 50);
          }).catch((error) => setFault((error as Error).message));
        }}>Cargar más</button>}
        <section className="templates"><h2>{workflows.length ? 'Plantillas' : 'Empezá con una plantilla'}</h2>
          <div className="template-grid">
            <button className="template-card" onClick={() => setPreset('support_ai')}><span className="node-icon tone-purple"><Sparkles size={20} /></span>
              <span><strong>Soporte con IA</strong><small>Clasificá tickets con Ollama y revisá los casos críticos.</small></span><ArrowRight size={18} /></button>
            <button className="template-card" onClick={() => setPreset('support_demo')}><span className="node-icon tone-teal"><Activity size={20} /></span>
              <span><strong>Soporte sin modelo</strong><small>Probá condiciones, aprobación y salida con datos de ejemplo.</small></span><ArrowRight size={18} /></button>
            <button className="template-card" onClick={() => setPreset('blank')}><span className="node-icon tone-stone"><FlowIcon size={20} /></span>
              <span><strong>Lienzo en blanco</strong><small>Armá tu propio flujo desde el disparador manual.</small></span><ArrowRight size={18} /></button>
          </div>
          {!workflows.length && loaded && <div className="library-foot"><ArrowDownToLine size={15} /> Los flujos y sus resultados se guardan en tu máquina.</div>}
        </section>
      </div>}
    </main>
    {preset !== null && <NewWorkflow preset={preset} onClose={() => setPreset(null)} created={(id) => {
      setPreset(null); update(); navigate({ type: 'workflow', id });
    }} />}
  </div>;
}
