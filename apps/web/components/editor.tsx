'use client';

import { useState, type FormEvent, type ReactNode } from 'react';
import { ArrowRight, Cable, Check, ChevronDown, CircleHelp, CirclePlus, DraftingCompass, ExternalLink, GitBranch, Plus, Trash2 } from 'lucide-react';
import { type Connector, type Credential, type FlowNode, type Graph, type NodeType } from '../lib/api';
import { Canvas, initialConfig, nodeTypes } from './graph';
import { Empty, ErrorBox } from './ui';

type Config = NonNullable<FlowNode['config']>;

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}</label>;
}

function JsonField({ label, value, onChange, onValidity }: {
  label: string; value: unknown; onChange: (value: Config[string]) => void; onValidity: (valid: boolean) => void;
}) {
  const [text, setText] = useState(() => JSON.stringify(value ?? null, null, 2));
  const [invalid, setInvalid] = useState(false);
  return <Field label={label}>
    <textarea className="code-input" value={text} rows={5} spellCheck={false} aria-invalid={invalid} onChange={(event) => {
      const next = event.target.value;
      setText(next);
      try {
        onChange(JSON.parse(next));
        setInvalid(false);
        onValidity(true);
      } catch {
        setInvalid(true);
        onValidity(false);
      }
    }} />
    {invalid && <small className="field-error">Revisá la sintaxis JSON.</small>}
  </Field>;
}

function NodeInspector({ node, graph, connectors, credentials, model, update, remove, connect, removeEdge, onValidity }: {
  node: FlowNode; graph: Graph; connectors: Connector[]; credentials: Credential[]; model: string;
  update: (node: FlowNode) => void; remove: () => void; connect: (target: string, branch?: 'true' | 'false') => void;
  removeEdge: (id: string) => void; onValidity: (key: string, valid: boolean) => void;
}) {
  const [target, setTarget] = useState('');
  const [branch, setBranch] = useState<'true' | 'false'>('true');
  const config = node.config ?? {};
  const kind = node.type;
  const type = nodeTypes[kind];
  const Icon = type.icon;
  const outgoing = graph.edges.filter((edge) => edge.source === node.id);
  const targets = graph.nodes.filter((item) => item.id !== node.id && item.type !== 'trigger');
  const set = (key: string, value: Config[string]) => update({ ...node, config: { ...config, [key]: value } });
  const str = (key: string, fallback = '') => typeof config[key] === 'string' ? String(config[key]) : fallback;
  const number = (key: string, fallback: number) => typeof config[key] === 'number' ? Number(config[key]) : fallback;
  const json = (label: string, key: string) => <JsonField key={key} label={label} value={config[key]}
    onChange={(value) => set(key, value)} onValidity={(valid) => onValidity(`${node.id}:${key}`, valid)} />;
  const path = (label: string) => <Field label={label}><input value={str('path')} placeholder="Ej. ticket.priority" onChange={(event) => set('path', event.target.value)} /></Field>;

  return <>
    <div className="inspector-node"><span className={`node-icon tone-${type.tone}`}><Icon size={19} /></span>
      <div><strong>{node.label || 'Nodo sin nombre'}</strong><small>{type.label}</small></div></div>
    <div className="inspector-fields">
      <Field label="Nombre del nodo"><input value={node.label} maxLength={80} onChange={(event) => update({ ...node, label: event.target.value })} /></Field>
      {kind === 'trigger' && <p className="field-hint">Entrega el JSON que cargás al iniciar una ejecución.</p>}
      {kind === 'llm' && <>
        <Field label="Modelo de Ollama"><input value={str('model', model)} maxLength={100} onChange={(event) => set('model', event.target.value)} /></Field>
        <Field label="Instrucciones"><textarea value={str('prompt')} rows={5} maxLength={4000} onChange={(event) => set('prompt', event.target.value)} /></Field>
        <div className="form-pair">
          <Field label="Máx. tokens"><input type="number" min={16} max={512} value={number('max_tokens', 192)} onChange={(event) => set('max_tokens', Number(event.target.value))} /></Field>
          <Field label="Espera (s)"><input type="number" min={5} max={120} value={number('timeout', 60)} onChange={(event) => set('timeout', Number(event.target.value))} /></Field>
        </div>
        {json('Esquema JSON de salida', 'schema')}
      </>}
      {kind === 'transform' && <>
        <Field label="Operación"><select value={str('operation', 'template')} onChange={(event) => {
          onValidity(`${node.id}:template`, true);
          set('operation', event.target.value);
        }}><option value="template">Mapear con plantilla</option><option value="select">Seleccionar una ruta</option></select></Field>
        {str('operation', 'template') === 'template' ? <>
          {json('Plantilla JSON', 'template')}
          <p className="field-hint">Usá <code>$input</code> para la entrada original y <code>$value</code> para el valor del nodo anterior.</p>
        </> : path('Ruta de entrada')}
      </>}
      {kind === 'condition' && <>
        {path('Ruta del valor')}
        <Field label="Comparación"><select value={str('operator', 'equals')} onChange={(event) => {
          onValidity(`${node.id}:value`, true);
          set('operator', event.target.value);
        }}>
          <option value="equals">Es igual a</option><option value="not_equals">Es distinto de</option>
          <option value="contains">Contiene</option><option value="exists">Existe</option>
        </select></Field>
        {str('operator', 'equals') !== 'exists' && json('Valor a comparar (JSON)', 'value')}
      </>}
      {kind === 'approval' && <>
        <Field label="Mensaje de revisión"><textarea value={str('message')} rows={4} maxLength={300} onChange={(event) => set('message', event.target.value)} /></Field>
        <Field label="Vence en minutos"><input type="number" min={1} max={1440} value={number('expires_minutes', 60)} onChange={(event) => set('expires_minutes', Number(event.target.value))} /></Field>
      </>}
      {kind === 'http' && <>
        <Field label="Destino autorizado"><select value={str('connector')} onChange={(event) => update({ ...node, config: { connector: event.target.value, credential_id: null } })}>
          <option value="">Elegí un conector</option>{connectors.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
        </select></Field>
        <Field label="Credencial"><select value={str('credential_id')} onChange={(event) => set('credential_id', event.target.value || null)}>
          <option value="">Sin credencial</option>{credentials.filter((item) => item.connector === str('connector'))
            .map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></Field>
        <p className="field-hint">POST con revisión humana. Configurá destinos en Integraciones.</p>
      </>}
      {kind === 'output' && <>{path('Ruta del resultado')}<p className="field-hint">Dejá el campo vacío para guardar el valor completo.</p></>}
    </div>
    {kind !== 'output' && <div className="inspector-connections">
      <h3><Cable size={15} /> Conexiones</h3>
      {outgoing.map((edge) => <div className="edge-row" key={edge.id}><span>{edge.branch && (edge.branch === 'true' ? 'Sí · ' : 'No · ')}{graph.nodes.find((item) => item.id === edge.target)?.label}</span>
        <button type="button" className="icon-button" aria-label={`Quitar conexión a ${edge.target}`} onClick={() => removeEdge(edge.id)}><Trash2 size={14} /></button></div>)}
      {targets.length > 0 && <form className="connect-form" onSubmit={(event: FormEvent) => {
        event.preventDefault();
        connect(target, kind === 'condition' ? branch : undefined);
        setTarget('');
      }}>
        {kind === 'condition' && <select aria-label="Rama" value={branch} onChange={(event) => setBranch(event.target.value as 'true' | 'false')}><option value="true">Sí</option><option value="false">No</option></select>}
        <select value={target} aria-label="Nodo de destino" onChange={(event) => setTarget(event.target.value)} required>
          <option value="">Conectar a…</option>{targets.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
        <button type="submit" className="icon-button" aria-label="Crear conexión"><ArrowRight size={16} /></button>
      </form>}
    </div>}
    {kind !== 'trigger' && <button type="button" className="delete-node" onClick={remove}><Trash2 size={15} /> Eliminar nodo</button>}
  </>;
}

export function Editor({ graph, selected, setSelected, updateGraph, model, connectors, credentials, onValidity, valid, errors, published }: {
  graph: Graph; selected: string | null; setSelected: (value: string | null) => void; updateGraph: (graph: Graph) => void;
  model: string; connectors: Connector[]; credentials: Credential[]; onValidity: (key: string, valid: boolean) => void;
  valid: boolean; errors: string[]; published: string | null;
}) {
  const [palette, setPalette] = useState(false);
  const current = graph.nodes.find((item) => item.id === selected);
  function add(type: NodeType) {
    if (graph.nodes.length >= 30) return;
    const id = crypto.randomUUID();
    const anchor = current?.position ?? graph.nodes[graph.nodes.length - 1]?.position ?? { x: 0, y: 0 };
    const item = { id, label: nodeTypes[type].label, type, position: { x: Math.min(anchor.x + 200, 9900), y: Math.min(anchor.y + 120, 9900) }, config: initialConfig(type, model) };
    updateGraph({ ...graph, nodes: [...graph.nodes, item] });
    setSelected(id);
    setPalette(false);
  }
  function connect(source: string, target: string, branch: 'true' | 'false' | null = null) {
    if (source === target || graph.edges.length >= 120 || graph.edges.some((item) => item.source === source && item.target === target && (item.branch ?? null) === branch)) return;
    updateGraph({ ...graph, edges: [...graph.edges, { id: crypto.randomUUID(), source, target, branch }] });
  }
  function removeEdge(id: string) {
    updateGraph({ ...graph, edges: graph.edges.filter((edge) => edge.id !== id) });
  }
  return <div className="editor-shell">
    <section className="editor-main" aria-label="Editor del grafo">
      <div className="canvas-toolbar">
        <div className="canvas-title"><DraftingCompass size={17} /><strong>Lienzo</strong><span>{graph.nodes.length} {graph.nodes.length === 1 ? 'nodo' : 'nodos'}</span></div>
        <div className="palette-anchor">
          <button className="button button-soft" type="button" aria-expanded={palette} disabled={graph.nodes.length >= 30}
            onClick={() => setPalette(!palette)}><Plus size={16} /> Agregar nodo <ChevronDown size={13} /></button>
          {palette && <div className="palette" onKeyDown={(event) => { if (event.key === 'Escape') setPalette(false); }}>
            {Object.entries(nodeTypes).filter(([kind]) => kind !== 'trigger' || !graph.nodes.some((node) => node.type === 'trigger'))
              .map(([kind, item]) => <button type="button" key={kind} onClick={() => add(kind as NodeType)}>
                <span className={`node-icon tone-${item.tone}`}><item.icon size={16} /></span><span><strong>{item.label}</strong><small>{item.detail}</small></span>
              </button>)}
          </div>}
        </div>
      </div>
      <div className="canvas-area"><Canvas graph={graph} selected={selected} onSelect={setSelected} onConnect={connect}
        onRemoveEdges={(ids) => updateGraph({ ...graph, edges: graph.edges.filter((edge) => !ids.has(edge.id)) })}
        onPositions={(positions) => updateGraph({ ...graph, nodes: graph.nodes.map((node) => positions.has(node.id) ? { ...node, position: positions.get(node.id)! } : node) })} />
        {!graph.edges.length && graph.nodes.length <= 1 && <div className="canvas-tip"><CirclePlus size={16} /> Agregá un nodo y conectalo al disparador.</div>}
      </div>
      <div className="canvas-foot">
        <span><GitBranch size={15} /> {graph.edges.length} {graph.edges.length === 1 ? 'conexión' : 'conexiones'}</span>
        {valid && <span className="valid-label"><Check size={15} /> Grafo válido</span>}
        {published && <span><ExternalLink size={14} /> {published}</span>}
      </div>
      {errors.length > 0 && <div className="validation-errors"><ErrorBox><ul>{errors.map((issue) => <li key={issue}>{issue}</li>)}</ul></ErrorBox></div>}
    </section>
    <aside className="inspector" aria-label="Inspector de nodos">
      <div className="inspector-title"><h2>Inspector</h2><CircleHelp size={16} aria-hidden="true" /></div>
      <div className="inspector-scroll">
        <label className="node-picker"><span>Nodo seleccionado</span><select value={selected ?? ''} onChange={(event) => setSelected(event.target.value || null)}>
          <option value="">Seleccioná un nodo</option>{graph.nodes.map((node) => <option value={node.id} key={node.id}>{node.label}</option>)}
        </select></label>
        {current ? <NodeInspector key={current.id} node={current} graph={graph} model={model} connectors={connectors} credentials={credentials}
          onValidity={onValidity} update={(node) => updateGraph({ ...graph, nodes: graph.nodes.map((item) => item.id === node.id ? node : item) })}
          connect={(target, branch) => connect(current.id, target, branch)} removeEdge={removeEdge}
          remove={() => {
            for (const key of ['schema', 'template', 'value']) onValidity(`${current.id}:${key}`, true);
            updateGraph({ nodes: graph.nodes.filter((item) => item.id !== current.id), edges: graph.edges.filter((item) => item.source !== current.id && item.target !== current.id) });
            setSelected(null);
          }} /> : <Empty icon={<DraftingCompass size={23} />} title="Sin selección" detail="Elegí un nodo en el lienzo para ver su configuración." />}
      </div>
    </aside>
  </div>;
}
