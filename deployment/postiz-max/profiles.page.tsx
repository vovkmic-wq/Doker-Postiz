import { Metadata } from 'next';
import { ProfileInstancesPanel } from '@gitroom/frontend/components/editorial/profiles-panel';

export const dynamic = 'force-dynamic';
export const metadata: Metadata = { title: 'Postiz — Экземпляры редакции' };

export default function ProfilesPage() {
  const instanceId = process.env.EDITORIAL_INSTANCE_ID || '';
  const profile = process.env.EDITORIAL_INSTANCE_PROFILE || '';
  if (!/^[a-z][a-z0-9-]{2,47}$/.test(instanceId) ||
      !['science', 'news', 'recipes', 'finance', 'trend-media'].includes(profile)) {
    return <main role="alert">Профиль экземпляра не настроен. Обратитесь к администратору.</main>;
  }
  return <ProfileInstancesPanel instanceId={instanceId} profile={profile} />;
}
