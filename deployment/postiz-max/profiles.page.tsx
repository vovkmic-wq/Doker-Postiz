import { Metadata } from 'next';
import { ProfileInstancesPanel } from '@gitroom/frontend/components/editorial/profiles-panel';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: 'Postiz — Экземпляры редакции' };

export default function ProfilesPage() { return <ProfileInstancesPanel />; }
