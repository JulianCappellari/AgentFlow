'use client';

import { memo, useMemo, useState } from 'react';
import {
  Background, BackgroundVariant, Handle, Position, ReactFlow, ReactFlowProvider,
  useReactFlow, type Connection, type Edge, type Node, type NodeProps,
} from '@xyflow/react';
import { ArrowDownToLine, Braces, GitBranch, Maximize2, Minus, Plus, Send, ShieldCheck, Sparkles, Zap } from 'lucide-react';
import type { FlowNode, Graph, NodeType } from '../lib/api';

export const nodeTypes = {
  trigger: { label: 'Inicio manual', short: 'Disparador', icon: Zap, tone: 'teal', detail: 'Entrada manual de datos' },
  llm: { label: 'Modelo de IA', short: 'Modelo local', icon: Sparkles, tone: 'purple', detail: 'Generación con Ollama' },
  transform: { label: 'Transformación', short: 'Transformación', icon: Braces, tone: 'blue', detail: 'Estructura y mapea datos' },
  condition: { label: 'Condición', short: 'Condición', icon: GitBranch, tone: 'amber', detail: 'Elige una rama' },
  approval: { label: 'Aprobación', short: 'Aprobación', icon: ShieldCheck, tone: 'rose', detail: 'Revisión humana' },
  http: { label: 'Conector HTTP', short: 'Conector HTTP', icon: Send, tone: 'blue', detail: 'Envía a un destino configurado' },
  output: { label: 'Salida', short: 'Salida', icon: ArrowDownToLine, tone: 'stone', detail: 'Guarda el resultado' },
} satisfies Record<NodeType, { label: string; short: string; icon: typeof Zap; tone: string; detail: string }>;

export function initialConfig(kind: NodeType, model: string) {
  switch (kind) {
    case 'llm': return { model, prompt: 'Resumí los datos de entrada.', max_tokens: 192, timeout: 60,
      schema: { type: 'object', properties: { summary: { type: 'string' } }, required: ['summary'], additionalProperties: false } };
    case 'transform': return { operation: 'template', template: '$value' };
    case 'condition': return { path: 'priority', operator: 'equals', value: 'critical' };
    case 'approval': return { message: 'Revisá el resultado para continuar.', expires_minutes: 60 };
    case 'http': return { connector: '', credential_id: null };
    default: return {};
  }
}

type CanvasNode = Node<{ item: FlowNode }, 'workflow'>;

function secondaryNodeText(node: FlowNode) {
  if (node.type === 'llm' && node.config?.model) return String(node.config.model);
  if (node.type === 'condition' && node.config?.path) return String(node.config.path);
  if (node.type === 'http' && node.config?.connector) return String(node.config.connector);
  return nodeTypes[node.type].detail;
}

const GraphNode = memo(function GraphNode({ data, selected }: NodeProps<CanvasNode>) {
  const node = data.item;
  const type = nodeTypes[node.type];
  const Icon = type.icon;
  return <div className={`graph-node tone-${type.tone}${selected ? ' selected' : ''}`}>
    {node.type !== 'trigger' && <Handle type="target" position={Position.Left} id="in" />}
    <div className="node-meta"><span className="node-icon"><Icon size={15} strokeWidth={2.15} /></span><span>{type.short}</span></div>
    <strong title={node.label}>{node.label}</strong>
    <small title={secondaryNodeText(node)}>{secondaryNodeText(node)}</small>
    {node.type === 'condition' ? <>
      <Handle type="source" position={Position.Right} id="true" style={{ top: '31%' }} />
      <Handle type="source" position={Position.Right} id="false" style={{ top: '73%' }} />
    </> : node.type !== 'output' && <Handle type="source" position={Position.Right} id="out" />}
  </div>;
});

const types = { workflow: GraphNode };
function Navigation() {
  const flow = useReactFlow();
  return <div className="canvas-nav" aria-label="Controles del lienzo">
    <button aria-label="Alejar" title="Alejar" onClick={() => void flow.zoomOut()}><Minus size={16} /></button>
    <button aria-label="Ajustar al lienzo" title="Ajustar al lienzo" onClick={() => void flow.fitView({ padding: '22px', maxZoom: 1.1 })}><Maximize2 size={15} /></button>
    <button aria-label="Acercar" title="Acercar" onClick={() => void flow.zoomIn()}><Plus size={16} /></button>
  </div>;
}

interface Props {
  graph: Graph;
  selected: string | null;
  onSelect: (id: string | null) => void;
  onPositions: (positions: Map<string, { x: number; y: number }>) => void;
  onConnect: (source: string, target: string, branch?: 'true' | 'false' | null) => void;
  onRemoveEdges: (ids: Set<string>) => void;
}

export function Canvas({ graph, selected, onSelect, onPositions, onConnect, onRemoveEdges }: Props) {
  const [edgeSelection, setEdgeSelection] = useState<Set<string>>(new Set());
  const nodes = useMemo<CanvasNode[]>(() => graph.nodes.map((item) => ({
    id: item.id, position: item.position, data: { item }, type: 'workflow', selected: selected === item.id,
    ariaLabel: `${item.label}, ${nodeTypes[item.type].label}`,
  })), [graph.nodes, selected]);
  const edges = useMemo<Edge[]>(() => graph.edges.map((edge) => ({
    id: edge.id, source: edge.source, target: edge.target, sourceHandle: edge.branch ?? 'out', targetHandle: 'in',
    type: 'smoothstep', selected: edgeSelection.has(edge.id),
    label: edge.branch === 'true' ? 'Sí' : edge.branch === 'false' ? 'No' : undefined,
    className: edge.branch === 'true' ? 'branch-true' : edge.branch === 'false' ? 'branch-false' : undefined,
    labelBgPadding: [6, 4], labelBgBorderRadius: 5,
  })), [graph.edges, edgeSelection]);
  function connect(connection: Connection) {
    const branch = connection.sourceHandle;
    onConnect(connection.source, connection.target, branch === 'true' || branch === 'false' ? branch : null);
  }
  return <ReactFlowProvider>
    <ReactFlow nodes={nodes} edges={edges} nodeTypes={types} fitView
      fitViewOptions={{ padding: '22px', maxZoom: 1.1 }} minZoom={0.18} maxZoom={2}
      onConnect={connect} onNodeClick={(_, node) => onSelect(node.id)} onPaneClick={() => onSelect(null)}
      onNodesChange={(changes) => {
        const positions = new Map<string, { x: number; y: number }>();
        for (const change of changes) {
          if (change.type === 'position' && change.position) positions.set(change.id, change.position);
          if (change.type === 'select' && change.selected) onSelect(change.id);
        }
        if (positions.size) onPositions(positions);
      }}
      onEdgesChange={(changes) => {
        const removed = new Set(changes.getByType('remove').map((change) => change.id));
        if (removed.size) onRemoveEdges(removed);
        const selection = changes.getByType('select');
        if (selection.length) setEdgeSelection((prior) => {
          const next = new Set(prior);
          for (const change of selection) {
            if (change.selected) next.add(change.id);
            else next.delete(change.id);
          }
          return next;
        });
      }}
      nodesConnectable snapToGrid snapGrid={[8, 8]} selectionKeyCode="Shift" deleteKeyCode={['Backspace', 'Delete']}
      onBeforeDelete={async ({ nodes: removed }) => removed.length === 0}
      ariaLabelConfig={{ 'node.a11yDescription.default': 'Presioná Enter para seleccionar o Tab para navegar.' }}>
      <Background variant={BackgroundVariant.Dots} gap={23} size={1.5} color="#d1cdc6" />
      <Navigation />
    </ReactFlow>
  </ReactFlowProvider>;
}
