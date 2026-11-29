'use client';

import { useEffect, useId, useRef, type ReactNode } from 'react';
import { CircleAlert, LoaderCircle, Workflow, X } from 'lucide-react';
import { statusText, type RunStatus } from '../lib/api';

export function Brand() {
  return <div className="brand"><span className="brand-mark"><Workflow size={20} strokeWidth={2.2} /></span><span>AgentFlow</span></div>;
}

export function Status({ status }: { status: RunStatus }) {
  return <span className={`status status-${status}`}><i />{statusText[status]}</span>;
}

export function ErrorBox({ children }: { children: ReactNode }) {
  return <div className="error-box" role="alert"><CircleAlert size={17} /><div>{children}</div></div>;
}

export function Empty({ icon, title, detail, action }: { icon: ReactNode; title: string; detail?: string; action?: ReactNode }) {
  return <div className="empty"><div className="empty-icon">{icon}</div><h2>{title}</h2>{detail && <p>{detail}</p>}{action}</div>;
}

export function Loading({ label = 'Cargando…' }: { label?: string }) {
  return <div className="loading" role="status"><LoaderCircle size={17} className="spinner" />{label}</div>;
}

export function Modal({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const label = useId();
  useEffect(() => {
    const element = dialog.current;
    const opener = document.activeElement;
    element?.showModal();
    return () => {
      element?.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);
  return <dialog ref={dialog} aria-labelledby={label} onCancel={(event) => { event.preventDefault(); onClose(); }}>
    <div className="dialog-heading"><h2 id={label}>{title}</h2><button className="icon-button" type="button" onClick={onClose} aria-label="Cerrar"><X size={19} /></button></div>
    {children}
  </dialog>;
}

export function DetailsJson({ label, value }: { label: string; value: unknown }) {
  return <details className="data-details"><summary>{label}</summary><pre>{JSON.stringify(value, null, 2)}</pre></details>;
}
