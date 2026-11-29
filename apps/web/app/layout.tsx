import type { Metadata } from 'next';
import '@fontsource-variable/ibm-plex-sans/wght.css';
import '@fontsource/ibm-plex-mono/latin-400.css';
import '@xyflow/react/dist/style.css';
import './styles.css';

export const metadata: Metadata = {
  title: 'AgentFlow — Estudio de automatización',
  description: 'Diseñá, ejecutá y supervisá flujos de trabajo locales.',
  icons: { icon: '/icon.svg' },
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="es-AR"><body>{children}</body></html>;
}
